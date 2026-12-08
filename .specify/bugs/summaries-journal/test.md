# Bug Verification: saved summaries are written outside the library's lock and journal

- **Slug**: summaries-journal
- **Tested**: 2026-12-08
- **Assessment**: ./assessment.md
- **Fix**: ./fix.md
- **Result**: verified

## Summary

None of the assessment's six cases reproduces through the path `summarize --save` now takes. A save
that meets a busy library is refused before any model call. While a summary to be saved is being
made, removing, replacing or resetting its book is refused. Regeneration journals each save, and
reports a lost record instead of failing after the switch. A save killed between its two moves is
finished at the restart. The unit suite and lint pass, with no regression.

## Checks Performed

| Check | Command / Action | Result | Notes |
|-------|------------------|--------|-------|
| Reproduction (post-fix), the six cases through the service | `PYTHONPATH=. uv run python summaries_journal_postfix.py` (scratch script, the assessment's harness: fake models, real files, SQLite, lock and journal) | pass | 1: refused, no model call, nothing written. 2 to 4: the other process refused, and the record saved names the book in the catalog, at revision 1. 5: a `save_summary` entry after `reindex_all`'s. 6: the report comes back twice, the lost record among the failed, the other summary regenerated. |
| Reproduction (post-fix), a save killed between its moves | the same script, `Path.replace` dying after the first move, then a new `Library` | pass | Recovery reports `save_summary book_001`, and leaves the new text with the new record, no partial and no open entry. |
| The assessment's original script | `PYTHONPATH=. uv run python summaries_journal_repro.py` | as expected | 5 and 6 now behave as above. 1 to 4 still write, because the script calls `ChapterSummarizer.save` itself, below the service, where the lock is. No code in `app/` calls it unlocked (next row). |
| Callers of the summarizers' save | `grep` over `app/` | pass | `SummaryService` (both methods, under the lock), `_regenerate_summaries` (under `reindex_all`'s lock), and `EnsembleSummarizer.save`, reached only from the service. The Gradio tab saves nothing. |
| New tests | `uv run pytest tests/unit/test_summary_saving.py` | pass | 11 passed. |
| Changed modules | `uv run pytest tests/unit/test_commands.py tests/unit/test_recovery.py tests/unit/test_library_rebuild.py tests/unit/test_book_lifecycle.py tests/unit/test_interface.py` | pass | 435 passed, the three new command tests among them. |
| Regression suite | `make test` | pass | 1863 passed, 126 deselected (integration). |
| Lint | `make lint-check` | pass | All checks passed, 164 files formatted. |
| On the stack | `summarize --save` in the app container | skipped | Deploying the branch takes `make up`, which recreates the app container and empties the library. The assessment's cases were never seen on the stack either: they were shown with the same harness. No prompt, parser of model output, judge or ingestion code changed. |

## Output Excerpts

```text
== 1. A save while another change holds the lock
refused: Another operation is changing the library. Try again when it finishes.
model calls: 0 | summaries: []
== 2. Removing the book while its summary is being made
the other process: refused: Another operation is changing the library. Try again when it finishes.
catalog: book_001 'first' r1 | saved record's book_title: 'first'
== 5. reindex-all's journal, with --regenerate-summaries
[('begin', 'reindex_all'), ('end',), ('begin', 'save_summary'), ('end',)]
== 6. A record lost (a save cut short before the fix), then reindex-all --regenerate-summaries
attempt 1: regenerated 1, failed ("book_001, chapter_01_brief: its record can't be read ([Errno 2] No such file or directory: '…/data/summaries/book_001/chapter_01_brief.json')",)
  active index after it: v2, open journal entries: []
== Extra. A save killed between moving the record in and the text, then a restart
recovered: ['save_summary book_001']
text: '## New\nwritten again' | record: {'text': 'new'} | files: ['summaries/book_001/chapter_01_brief.json', 'summaries/book_001/chapter_01_brief.md']
```

```text
==================== 1863 passed, 126 deselected in 50.65s =====================
```

## Residual Risks

- **The lock is the service's, not the summarizer's.** `ChapterSummarizer.save` is journaled, but
  a future caller outside `SummaryService` or a library operation would save without the lock, as
  the original script still shows. Every caller today holds it.
- **A record lost before the fix is reported at every regeneration** until the summary's `.md` is
  deleted by hand, since nothing can tell what made it. Only a library made before the fix can hold
  one, and none survives `make up`.
- **The library is busy while a summary is saved**: about 104 s with gpt-oss, more for an ensemble.
  The Library tab's changes are refused meanwhile, as the owner chose. Not observed on the stack.

## Recommendation

Close the bug once its pull request merges: verified with the assessment's harness, through the
service the commands now call, and by the unit suite. Running `summarize --save` on the stack, beside
an addition in the Library tab, can wait for the next `make up`, since that recreates the app
container and empties the library.

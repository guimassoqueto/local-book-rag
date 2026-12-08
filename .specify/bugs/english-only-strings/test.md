# Bug Verification: two fixed strings are always in English, whatever the request's language

- **Slug**: english-only-strings
- **Tested**: 2026-12-08
- **Assessment**: ./assessment.md
- **Fix**: ./fix.md
- **Result**: verified

## Summary

Neither string reproduces in English any more where its language is known. The Chat tab answers a
question that retrieves nothing in the question's language, or in the one chosen. A Portuguese
book's summary, shown or saved with `summarize --save`, ends under "## Referências". The new tests
fail on `main` for the bug's reason, the suite and lint pass, and the strip gives `main`'s result on
every stored real summary. Verifying through the commands found that `ask` never prints the sentence
at all, which is recorded as iss-iqh.

## Checks Performed

| Check | Command / Action | Result | Notes |
|-------|------------------|--------|-------|
| Reproduction (post-fix), the services | `english_only_repro.py` (the assessment's script, in the session's scratchpad) | pass | Portuguese sentence with and without `Portuguese` chosen; the summary ends under "## Referências". |
| Reproduction (post-fix), the Chat tab | `english_only_commands.py`: the tab's `ask` handler, as `tests/unit/test_interface.py` drives it, chapter 9 of a two-chapter book | pass | Portuguese for a Portuguese question, and for an English one with Portuguese chosen; German with German chosen; English for an English question. |
| Reproduction (post-fix), `summarize --save` | the same script, `main._summarize` with `save=True` | pass | The printed summary and the saved `chapter_01_brief.md` end under "## Referências". |
| Reproduction (post-fix), `ask` | the same script, `main._ask` | see notes | The command prints no answer text when nothing is retrieved, before or after the fix, only "Sources:" and "The model found no answer in the sources.". The assessment's "or with `ask`" was wrong about that. Recorded as iss-iqh. |
| New tests against `main` | a worktree of `main` (`d67acbc`) with this branch's four test files | fail, as they should | 20 fail: the nothing-retrieved sentence in each language and spelling (11), the ensemble's (2), the heading in each language (5), the judge under Referências and Quellen (2). 19 pass there, which pin what mustn't change: English fallbacks, an English heading coming off, a heading the model wrote staying. `test_language.py`'s new tests import symbols `main` lacks. |
| New and updated tests | `make test` | pass | Included below. |
| Regression suite | `make test` | pass | 1907 passed, 126 deselected (integration). |
| The strip on real output | the 36 summaries stored whole in the local `rows.csv` of the two ensemble summary runs | pass | `without_references` gives `main`'s result on all 36, and with the heading swapped for each of the six, the model's text back on all 36. |
| Lint | `make lint-check` | pass | All checks passed, 164 files formatted. |
| On the stack | the Chat tab and `summarize` in the app container | skipped | Deploying the branch takes `make up`, which recreates the app container and empties the library. No prompt changed, and the strip was checked on the stored real summaries. |

## Output Excerpts

```text
== The Chat tab, chapter 9 of a two-chapter book
'Quem é o autor deste liv'…, answer in 'Same as the question':
  'As fontes selecionadas não têm nenhum trecho que possa responder a esta pergunta.'
'Who wrote this book, and'…, answer in 'Portuguese':
  'As fontes selecionadas não têm nenhum trecho que possa responder a esta pergunta.'
'Who wrote this book, and'…, answer in 'German':
  'Die ausgewählten Quellen enthalten keine Textstelle, die diese Frage beantworten könnte.'
'Who wrote this book, and'…, answer in 'Same as the question':
  'The selected sources hold no passage that could answer this question.'

== summarize --save, chapter 1
saved file's last heading: ## Referências
```

```text
# main, with this branch's tests
E       AssertionError: assert 'The selected...his question.' == 'As fontes se...sta pergunta.'
18 failed, 19 passed, 267 deselected in 1.81s      (plus the ensemble's 2 failed)

# this branch
==================== 1907 passed, 126 deselected in 51.07s =====================
strip == main's on the stored summaries: 36 / 36
```

## Residual Risks

- **`ask` shows neither sentence.** When nothing is retrieved, the command prints only its own
  English lines, saying a model found no answer although none was asked (iss-iqh). The fix changes
  the answer's text, which the Chat tab shows and the command doesn't.
- **A language code given to `--language` reaches the prompt as the code** (iss-leo). The fixed
  texts now follow `pt`, and the model is still told "Write in pt".
- **The translations** were written for this fix. The owner can check the Portuguese ones in review.
- **Summaries saved before the fix** keep "## References" until regenerated. Cloud and ensemble ones,
  which regeneration keeps, keep it for good. All still lose their references to the judge, the rows
  and the synthesizer.

## Recommendation

Close iss-jxm and iss-9xg once the pull request merges: verified through the services, the Chat
tab's handler and `summarize --save` with the unit tests' harness, on the stored real summaries, and
by tests that fail on `main`. iss-iqh and iss-leo carry what verification found beyond them.

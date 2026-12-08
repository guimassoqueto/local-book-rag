# Bug Fix: two fixed strings are always in English, whatever the request's language

- **Slug**: english-only-strings
- **Fixed**: 2026-12-08
- **Assessment**: ./assessment.md
- **Status**: applied

## Summary

The answer when nothing is retrieved, and the heading a summary's references go under, now have one
version per language the application asks replies in, picked as the model's language is, with
English for any other. A summary's references come off under any of the six headings, English
included, and only as the final block of reference lines the application appends.

## Changes

| File | Change | Notes |
|------|--------|-------|
| `app/ingestion/language.py` | modified | `known_language()`: one of the six names, from a name in any case or a code, or None. |
| `app/generation/question_answering.py` | modified | `_NOTHING_RETRIEVED`, six sentences; `NOTHING_RETRIEVED` stays the English one. `answer_language(question, language)`, the language chosen or the question's, among the six. `nothing_retrieved(question, language)`. `_nothing_retrieved` takes the language. |
| `app/generation/ensemble_answers.py` | modified | `all_abstained` through `answer_language`, same results; `_ALL_ABSTAINED_BY_NAME` removed. The `NOTHING_RETRIEVED` outcome writes `nothing_retrieved(question, language)`. |
| `app/generation/summarization.py` | modified | `_REFERENCES`, six headings. `_with_references` takes the summary's language, `run.language or run.book_language`. `without_references` removes `_REFERENCES_BLOCK`: a final block of reference lines under any of the six headings. |
| `tests/unit/test_language.py` | added tests | `known_language`, and every configured response language and supported code has its texts in all four tables. |
| `tests/unit/test_question_answering.py` | added tests | Nothing retrieved: in the question's language, in the language chosen by name or code, as each of the six, and in English otherwise. |
| `tests/unit/test_ensemble_answers.py` | added test | The ensemble's nothing-retrieved outcome, asked in Portuguese or with `pt` chosen. |
| `tests/unit/test_summarization.py` | added tests | The heading in the summary's language; the strip in every language; an English heading saved before the fix; a heading the model wrote itself stays. |
| `tests/unit/test_summary_metrics.py` | modified test | The judge reads no references under References, Referências or Quellen. |
| `README.md` | modified | Chat: the nothing-retrieved abstention's language. Summaries: the references' heading. |
| `docs/decisions.md` | modified | Generation: what the application writes in a reply is in the reply's language too. |
| `docs/benchmark-results.md` | modified | The heading moves from Known limitations to the changes the benchmarks led to. |

## Diff Highlights

```python
# app/generation/question_answering.py
def answer_language(question: str, language: str | None) -> str | None:
    return known_language(language or question_language(question))


def nothing_retrieved(question: str, language: str | None) -> str:
    return _NOTHING_RETRIEVED.get(answer_language(question, language) or "English", NOTHING_RETRIEVED)
```

```python
# app/generation/summarization.py
_REFERENCES_BLOCK = re.compile(
    r"\n\n## (?:" + "|".join(map(re.escape, _REFERENCES.values())) + r")\n\n(?:- \[\d+\] [^\n]*(?:\n|\Z))+\s*\Z"
)
...
    heading = _REFERENCES.get(known_language(language) or "English", _REFERENCES["English"])
    return f"{text.rstrip()}\n\n## {heading}\n\n" + "\n".join(lines)
```

## Tests Added or Updated

- `tests/unit/test_language.py::test_a_language_is_known_by_its_name_in_any_case_or_its_code`, ten
  cases, codes, cases, unknown names and None.
- `tests/unit/test_language.py::test_every_language_a_reply_can_be_asked_in_has_its_texts`: every
  `generation.response_languages` name and `languages.supported` code has the nothing-retrieved
  sentence, the abstention of every member, the references' heading and the summary's sections.
- `tests/unit/test_question_answering.py::test_nothing_retrieved_answers_in_the_question_language`
- `::test_nothing_retrieved_answers_in_the_language_chosen_by_name_or_code`: five spellings.
- `::test_nothing_retrieved_reads_as_each_language`: `language_matches`, the benchmark's own check,
  for the six.
- `::test_nothing_retrieved_answers_in_english_otherwise`: Klingon, and "Why?", too short to tell.
- `tests/unit/test_ensemble_answers.py::test_when_nothing_is_retrieved_the_answer_is_in_the_language_the_members_would_have_answered_in`:
  asked in Portuguese, and Portuguese chosen as `pt`. No model is called.
- `tests/unit/test_summarization.py::test_the_references_heading_is_in_the_summary_language`: seven
  cases, the book's language, the one chosen by name, in lower case or by code, and Japanese,
  which gets English.
- `::test_a_summary_without_its_references_is_what_the_model_wrote_in_every_language`: `uncited`
  gives back the model's text for a book in each of the six.
- `::test_an_english_heading_saved_before_the_headings_followed_the_language_still_comes_off`
- `::test_a_heading_the_model_wrote_itself_stays`
- `tests/unit/test_summary_metrics.py::test_the_judge_reads_only_what_the_model_wrote`, now for
  three headings.
- Unchanged and passing: the tests expecting `NOTHING_RETRIEVED` (asked in English), `all_abstained`'s
  in any case or by code, and every test that splits a summary on "## References" (English books).

## Local Verification

- The assessment's reproduction (`english_only_repro.py`, in the session's scratchpad): the
  Portuguese question gets "As fontes selecionadas não têm nenhum trecho que possa responder a esta
  pergunta." with and without `Portuguese` chosen, and the Portuguese book's summary ends under
  "## Referências".
- The strip on real output: the 36 summaries stored whole in the local `rows.csv` of the two ensemble
  summary runs (gpt-oss:20b, gemma4:12b, qwen3.5:9b, the ensemble; *Quincas Borba*, *Think Python*,
  *On Liberty*). The new `without_references` gives what the old one gave on all 36. With their
  heading replaced by each of the six, it gives the model's text back, 36 of 36 for each.
- `make lint`, `make lint-check` → all checks passed, 164 files formatted.
- `make test` → 1907 passed, 126 deselected (integration).
- Not run: the real models. No prompt changed, and no parser of the model's own text: the
  heading is the application's, and the strip is checked on the stored real summaries above.

## Deviations from Assessment

- **`answer_language` lives in `question_answering.py`**, beside `nothing_retrieved`, and
  `ensemble_answers.py` imports it from there, as it already imported from that module. The
  assessment had the shared lookup in `app/ingestion/language.py` alone. `known_language` is there,
  and `answer_language` adds the question's language for the two answer texts.
- **`prompts.py` is unchanged.** The summary's language is `run.language or run.book_language`,
  named by `known_language`, which takes a book's code as well as a name. Sharing
  `_summary_language` would have handed it a name already, for the same result.

## Follow-ups

- **iss-leo**, "A --language given as a code reaches the prompt as the code" (bug, priority 3,
  discovered from iss-jxm). `ask --language pt` tells the model "Write your reply in pt", and
  `summarize --language pt` "Write in pt", the instruction `docs/decisions.md` records failing
  for a book's code. `_sections()` looks the language up by exact name too. The prompts could name
  it with `known_language`, but a prompt change needs a check on the real models.
- **iss-iqh**, "ask says the model found no answer when nothing was retrieved" (bug, priority 3,
  discovered from iss-jxm, found by the verification in `test.md`). The `ask` command prints only
  what a model streams, so when nothing is retrieved it prints no answer text, the sentence this fix
  translates included, and says "The model found no answer in the sources." although no model was
  asked. The ensemble's `ask` prints neither for its nothing-retrieved outcome.

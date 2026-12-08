# Bug Assessment: two fixed strings are always in English, whatever the request's language

- **Slug**: english-only-strings
- **Created**: 2026-12-08
- **Source**: pasted text (beads iss-jxm and iss-9xg, assessed and fixed together)
- **Verdict**: valid
- **Severity**: low

## Report (verbatim or summarized)

iss-jxm, "The answer when nothing is retrieved is always in English":

> app/generation/question_answering.py:37, NOTHING_RETRIEVED = 'The selected sources hold no
> passage that could answer this question.', is the answer's text when the search finds no passage
> (line 341), whatever the question's language or the language chosen, so a question in Portuguese
> gets an English answer. Found on feat/llm-ensemble while fixing the same fault in the ensemble's
> sentence for a panel that abstained (specs/013-llm-ensemble, FR-012), which the benchmark's
> language consistency caught: ensemble_generation_20261206T204648933383Z answered five Portuguese
> questions in English. The ensemble's 'nothing retrieved' outcome reuses NOTHING_RETRIEVED as
> today. The benchmark never meets it, since every question retrieves passages. A fix could follow
> app/generation/ensemble_answers.py's _ALL_ABSTAINED, one sentence per language the prompts name.

iss-9xg, "A summary's References heading is always in English" (found in
`docs/benchmark-results.md`, Known limitations):

> A summary's "References" heading is always in English: app/generation/summarization.py:47
> hardcodes "## References", whatever language the summary was asked in.

The lines have moved since: the constant is at `question_answering.py:38` and used at line 403, the
heading at `summarization.py:48`.

## Symptom

Two texts that the application writes in place of the model are always in English. A question whose
search finds no passage gets "The selected sources hold no passage that could answer this question."
whether it was asked in Portuguese or another language was chosen, and every cited summary ends
with "## References" after a text in the summary's language. Expected: both in the language the
model was asked to reply in, as the ensemble's sentence for a panel that abstained already is.

## Reproduction

On `main` (`d67acbc`), with the unit tests' `Library` harness: real files, SQLite and embedded
ChromaDB, fake models. The script is
`/tmp/claude-1000/s/540200843979/scratchpad/english_only_repro.py`.

1. Add a Markdown book whose front matter says `language: pt`.
2. Ask it "Quem é o autor deste livro e por que ele escreveu sobre a raposa?", with a section filter
   that matches nothing, once with no language and once with `Portuguese` chosen.
3. Summarize its chapter 1, with the fake model replying in Portuguese.

```text
book: book_001 | language: pt
== iss-jxm: a question in Portuguese, with nothing retrieved
language=None: passages 0, abstained True
  'The selected sources hold no passage that could answer this question.'
language='Portuguese': passages 0, abstained True
  'The selected sources hold no passage that could answer this question.'
== iss-9xg: a summary of the Portuguese book
## Visão geral do capítulo

A raposa marrom salta sobre o cão preguiçoso e depois volta para a floresta para descansar. [1]

## References

- [1] “Um A raposa marrom salta sobre o cão preguiçoso e depois volta para a floresta…”
```

On real output: the two summary runs kept locally (`ensemble_summarization_20261206T202429980417Z`
and `…20261207T000531154524Z`) store each summary whole in `rows.csv`. Every summary of
*Quincas Borba*, written in Portuguese by gpt-oss:20b, gemma4:12b, qwen3.5:9b and the ensemble,
ends with "## References". The "nothing retrieved" sentence has never reached a benchmark, since
every dataset question retrieves passages. In the Chat tab, or with `ask`, it takes a filter that
leaves nothing to search.

## Suspected Code Paths

- `app/generation/question_answering.py:38` — `NOTHING_RETRIEVED`, one English sentence.
- `app/generation/question_answering.py:398-416` — `_nothing_retrieved(question, result, llm,
  attempts, started)` writes it as the answer's text. It isn't given the language, which is in scope
  at its caller, `stream_from` (line 304, `language` from line 280).
- `app/generation/ensemble_answers.py:347` — the ensemble's `NOTHING_RETRIEVED` outcome writes the
  same constant. `language` is in scope there too.
- `app/generation/ensemble_answers.py:62-87` — `_ALL_ABSTAINED` and `all_abstained(question,
  language)`: one sentence per language, picked from the language chosen or the question's
  (`question_language`), a name in any case or a code such as `pt`, English when neither is known.
  The pattern to follow, and a lookup the fix can share rather than copy.
- `app/generation/summarization.py:48` — `_REFERENCES = "\n\n## References\n\n"`.
- `app/generation/summarization.py:760-767` — `_with_references(text, citations)` appends it. Its
  caller, line 402, has the run's language and the book's (`run.language`, `run.book_language`).
- `app/generation/summarization.py:770-772` — `without_references(text)` splits on that one English
  heading. `uncited()` (line 732) calls it, and through them the summary judge
  (`app/evaluation/summary_metrics.py:88`), the benchmark's rows (`app/evaluation/benchmark.py:1166`)
  and the ensemble's synthesis prompt (`app/generation/ensemble_summaries.py:592`) read a summary
  without its references. A localized heading that it doesn't know would leave the references in
  all three: the judge once "read the references after a summary as the model's own words"
  (`docs/benchmark-results.md`).
- `app/generation/prompts.py:142-144, 155-220` — a summary's language is the one chosen, or the
  book's named (`_summary_language`), and its section headings are given to the model in that
  language from `_SECTIONS`, keyed by the six names. The References heading belongs with them.
- `app/ingestion/language.py:10, 22-35` — `_NAMES`, the six languages; `language_name(code)` and
  `question_language(text)`.
- `config/generation.yaml:54` — `response_languages`, the six names the Chat tab offers.
  `config/ingestion.yaml:3` — `supported: [en, pt, es, fr, de, it]`: every book's language is one of
  them, declared or detected (`app/ingestion/pipeline.py:83-92`), so a summary's language is always
  known.

## Root Cause Hypothesis

**Confidence: high.** Both texts were written before replies were asked for in a language, and
never revisited when they were. The prompts were localized (the language rule, the summary's
section headings in `_SECTIONS`), and so was the ensemble's sentence for a panel that abstained
(specs/013 FR-012, after the benchmark caught it), but these two texts are written by the application
rather than the model, and kept one English constant each.

## Proposed Remediation

**Preferred**: give each text one version per language the application asks replies in, picked as
the model's language was, with English when that language isn't one of them.

1. **One lookup for the reply's language.** A function, next to `language_name` in
   `app/ingestion/language.py`, that names one of the six languages from a name in any case or a code
   (`Portuguese`, `portuguese`, `pt`, `pt-BR`), or returns None. `all_abstained` uses it in place of
   its own lookup, unchanged in behavior, and the two fixes below use it too.
2. **Nothing retrieved.** `NOTHING_RETRIEVED` stays the English sentence, as `ALL_ABSTAINED` does,
   and a table of six sentences, with `nothing_retrieved(question, language)`, picks one from the
   language chosen or the question's, as `all_abstained` does. `_nothing_retrieved` takes the
   language, and so does the ensemble's `NOTHING_RETRIEVED` outcome. The answer stays an abstention
   (`insufficient_evidence=True`): nothing reads its text to decide that.
3. **References.** A table of six headings: References, Referências, Referencias, Références,
   Quellen, Riferimenti. `_with_references` takes the summary's language: the one chosen, or the
   book's, as `_summary_language` gives it to the prompts. `without_references` strips the block
   under any of the six headings, English included, so that summaries saved before the fix, and the
   cloud and ensemble summaries that regeneration keeps as they are, still come back without
   references. It strips only the block the application appends: the last heading, followed by
   reference lines only (`- [n] “…”`).
4. **A test that keeps the tables whole.** Every name in `generation.response_languages` and every
   code in `languages.supported` has a sentence and a heading, so a language added to the
   configuration without them fails a test rather than falling back to English unnoticed.

**Alternatives**:

- *Pick the heading from the summary's text* (`reply_language`) rather than from the language asked.
  It would follow a model that wrote in another language than asked, as gpt-oss once did, told
  "Write in pt". But the section headings come from the language asked, and the heading would sit
  under them, so it should agree with them. A misdetected short summary would also get a wrong
  heading.
- *Ask the model to write the text.* A model call for a sentence the application knows, and none
  can be made when nothing was retrieved: the point of that path is that no model is called.
- *Validate at startup that every response language has its texts* (Principle I's "all of
  `config/` is validated at startup"). Stricter than the test in part 4, but a language without
  a translation still works, in English, so it isn't a configuration error. The test catches the
  shipped configuration, which is what changes.

**Files likely to change**:

- `app/ingestion/language.py` — the shared lookup.
- `app/generation/question_answering.py` — the six sentences, `nothing_retrieved()`, and the
  language passed to `_nothing_retrieved`.
- `app/generation/ensemble_answers.py` — `all_abstained` through the shared lookup; the
  nothing-retrieved outcome in the request's language.
- `app/generation/summarization.py` — the six headings, `_with_references` with the summary's
  language, `without_references` for all six.
- `app/generation/prompts.py` — if `_summary_language` is shared rather than recomputed.
- `README.md` (Chat, Summaries), `docs/decisions.md` (Generation), `docs/benchmark-results.md`
  (the Known limitations line about the heading, marked fixed).
- Tests: `tests/unit/test_question_answering.py`, `tests/unit/test_ensemble_answers.py`,
  `tests/unit/test_summarization.py`, `tests/unit/test_summary_metrics.py`, and a test for the lookup.

**Tests to add or update**:

- Nothing retrieved: a Portuguese question gets the Portuguese sentence; an English one with
  `Portuguese`, `portuguese` or `pt` chosen gets it too; an unknown language (`Japanese`), or a
  question whose language can't be told, gets the English one. The ensemble's outcome likewise.
- The existing tests that expect `NOTHING_RETRIEVED` ask in English, or in a question too short to
  tell, and keep passing.
- References: a Portuguese book's summary ends with "## Referências"; an English book summarized in
  Spanish, with "## Referencias"; an unknown language asked, with "## References".
- `without_references` and `uncited` take every localized block off, and an English one, from real
  summaries: *Quincas Borba*'s from the stored `rows.csv`, with each heading's block appended. The
  summary judge's input has no references in a Portuguese summary.
- Every response language and supported code has a sentence and a heading.
- `all_abstained` gives what it gives today, through the shared lookup.

## Risks & Considerations

- **Principle V.** No prompt changes, and no parser of the model's own text: the heading is the
  application's, appended after the model's text, and `without_references` takes off only that
  block. In the 456 answers and summaries stored locally, no model wrote a references-like heading
  of its own (searched for References, Referências, Referencias, Références, Riferimenti, Quellen,
  Literatur, Fontes, Fuentes, Sources, Bibliography, as a Markdown heading): the 36 matches are all
  the application's block. A real summary run isn't needed to check the strip, since the stored
  summaries are the real output it applies to.
- **Principle VI.** No metric moves. The judge already read Portuguese summaries without their
  English references, and will without the Portuguese ones. The generation benchmark never reaches
  "nothing retrieved".
- **Principle VII.** The no-evidence path keeps working: the answer stays an abstention, decided by
  `insufficient_evidence`, not by its text.
- **Summaries saved before the fix** keep their English heading until regenerated, which writes the
  localized one. Cloud and ensemble summaries, which regeneration keeps as they are, keep it for good.
  Both still lose their references through `without_references`.
- **A language outside the six** (a `--language` such as Japanese, or one added to
  `response_languages`) gets the English texts, as `all_abstained` does today. Part 4's test covers
  additions to the configuration.
- **Out of scope**: the application's own words about a summary or an answer stay in English, as
  the interface's do: the downloaded file's title ("…, chapter 4"), its type line and its note
  ("Written by `gpt-oss:20b`, a local model."), and the commands' report lines. They describe the
  file or the run rather than stand in for the model's reply. Whether the downloaded file's should
  follow its summary's language is a question of its own, recorded as a follow-up if the owner
  wants it.

## Open Questions

- None blocking. The translations of the sentence and the heading are the fix's; the owner, who
  reads Portuguese, can check the Portuguese ones in review.

# Benchmark results

What the experiments in `benchmarks/experiments` found, from 2026-11-07 to 11, and from 2026-11-19
to 20 for the Markdown books. The result files are no longer kept, and `benchmarks/` isn't in the
repository: the experiments' last versions are in commit `c7bb785`, except `no_reranking`'s, in
`specs/007-retrieval-rows/benchmarks/`, and `generation`'s, `summarization`'s and `performance`'s,
in `specs/014-one-local-llm/benchmarks/`. The dataset's, whose books became Markdown in v0.5.0, is
in `specs/005-markdown-only/benchmarks/`. So this page is the record of the runs. Until "The
Markdown books", every run read the original PDF and EPUBs. Every number in it comes from those
files, and `book-rag benchmark-report` showed each run with the paired comparisons quoted below.

The runs that compared `gpt-oss:20b` with other local LLMs, and the local ensemble's, were deleted
with those models in v0.14.0, and can be read at the tag `v0.13.7` (`docs/decisions.md`, Removed).

The setup was an RTX 5060 Ti with 16 GB, a Ryzen 9 9950X3D, 60 GB of RAM and Ollama 0.40.15.
Models ran at the quantizations Ollama serves: MXFP4 for gpt-oss:20b. The dataset has 90 questions
over three books, of which 75 can be answered from them, and the key points of six chapters, two
per book.

Extraction and retrieval ran on commit `4fcd1cb`, and historical spelling on `608e9a4`, on
2026-11-09.

## How far to trust these numbers

- **The dataset is small.** Each comparison below went through a paired bootstrap (4,000
  resamples, 95% interval). A difference is called real only when its interval excludes zero, and
  most aren't.
- **The judge disagrees with itself.** A local model gave the same 75 answers, byte for byte, on
  two days, so every change in their scores is the judge's own. A single answer's faithfulness
  moved by 0.13 on average, and went from 0 to 1 for two of them. Correctness moved by 0.06 and
  relevance by 0.05. The average over the run moved by 0.03. So only averages over a whole run
  mean much, and faithfulness by book, over 25 answers, means little.
- **The judge is the model it judges.** gpt-oss:20b scores the answers and summaries gpt-oss:20b
  writes. It passed checks on cases with known answers before these runs, but a judge can still
  prefer its own way of writing.
- **The questions were written with the books open**, so they often share the book's words. That
  favors lexical search. Readers who paraphrase would see less of BM25's strength.
- **Automated scores are a first signal.** The conclusions below also rest on reading the answers
  and summaries.

## Extraction

Measured on the original PDF and EPUBs, before v0.5.0. The library reads Markdown only since then,
and the `extraction` kind went with the readers it compared (specs/005-markdown-only).

| Extractor | Book | TOC entries | TOC coverage | Chapters | Chunks | Pages covered |
| --- | --- | --- | --- | --- | --- | --- |
| pymupdf | quincas_borba | 6 | 1.000 | 205 | 454 | – |
| pymupdf | think_python | 240 | 1.000 | 23 | 425 | 0.967 |
| pymupdf | on_liberty | 14 | 1.000 | 11 | 176 | – |
| docling | quincas_borba | 6 | 1.000 | 205 | 454 | – |
| docling | think_python | 240 | 0.967 | 25 | 386 | 0.967 |
| docling | on_liberty | 14 | 1.000 | 11 | 176 | – |

Only *Think Python* is a PDF, so it is the only book where the extractors can differ: EPUBs don't
go through the PDF extractor. PyMuPDF keeps all 240 entries of the book's outline as headings.
Docling keeps 232, and detects 25 chapters where PyMuPDF detects 23. PyMuPDF stays the default for
born-digital PDFs like this one. Docling is there for layouts PyMuPDF reads badly, and this dataset
has none.

Before this run, PyMuPDF's pipeline lost 20 of those headings, and the metric hid it: see
"Changes these benchmarks led to", below.

## Retrieval

The 75 answerable questions, under nine configurations. Rerankers ran on the GPU here. By default
the reranker runs on the CPU, where it takes about 4 s per question.

| Variant | Recall@5 | Recall@10 | MRR | nDCG@10 | Context precision | Rerank p50 |
| --- | --- | --- | --- | --- | --- | --- |
| qwen3_dense | 0.802 | 0.841 | 0.793 | 0.746 | 0.776 | – |
| bge_m3_dense | 0.804 | 0.842 | 0.807 | 0.746 | 0.768 | – |
| bm25 | 0.851 | 0.929 | 0.877 | 0.822 | 0.840 | – |
| hybrid_weighted | 0.863 | 0.917 | 0.870 | 0.825 | 0.851 | – |
| hybrid_rrf | 0.851 | 0.924 | 0.842 | 0.811 | 0.821 | – |
| hybrid_rrf_qwen3_reranker (default) | 0.897 | 0.943 | 0.961 | 0.876 | 0.903 | 0.79 s |
| hybrid_rrf_bge_reranker | 0.912 | 0.954 | 0.931 | 0.885 | 0.909 | 0.38 s |
| chunks_300 | 0.837 | 0.913 | 0.902 | 0.830 | 0.884 | 0.53 s |
| chunks_800 | 0.938 | 0.959 | 0.956 | 0.908 | 0.920 | 1.15 s |

- **Reranking is the one change that clearly helps.** Over plain hybrid RRF it adds 0.119 to MRR
  (95% interval +0.068 to +0.176) and 0.047 to Recall@5 (+0.006 to +0.096). The passage holding
  the answer comes first for most questions.
- **The two rerankers are equivalent.** BGE's differences from Qwen3's (+0.014 Recall@5, −0.030
  MRR) are within noise, and it takes half the time.
- **Larger chunks find more of the evidence, which they would by construction.** 800 tokens adds
  0.041 to Recall@5 over 500 (+0.008 to +0.080), and 300 takes 0.060 away (−0.102 to −0.025). But
  a larger chunk holds more of the evidence just by holding more text, and costs 60% more prompt
  per question. Whether answers improve is untested, so 500 stays.
- **Hybrid search beats dense search alone** by 0.049 Recall@5 (+0.007 to +0.100), but not BM25
  alone (0.000).
- **Within noise:** the two embedding models (+0.001 Recall@5), BM25 against dense (+0.048), and
  weighted against RRF fusion (+0.012). The embedding comparison also compares chunk sizes, since
  chunks are counted with each model's tokenizer: bge-m3 makes 416 chunks of *Quincas Borba* where
  qwen3-embedding makes 454, and 457 of *Think Python* against 425.
- **Dense retrieval is weakest on the Portuguese novel.** On *Quincas Borba*, Recall@5 is 0.715
  for qwen3-embedding and 0.695 for bge-m3, against 0.803 for BM25. The default configuration
  reaches 0.886 there, 0.946 on *Think Python* and 0.861 on *On Liberty*.
- **Evidence spread across sections is what retrieval misses.** By category, the default
  configuration's Recall@5 is 1.000 for factual questions, 0.960 for questions about one chapter,
  0.887 for conceptual ones and 0.640 across sections: five passages can't hold evidence from up
  to six places. One question has no evidence at all in its top five, and 14 have part of it,
  10 of them multi-section.

Context recall is left out of the table because it equals Recall@5 here, by construction.

## Historical spelling

Lexical search with and without old Portuguese spellings matching modern ones
(`bm25.historical_spelling`, `specs/001-historical-spelling`). The experiment
`historical_spelling` ran it alone and in the default configuration, on the 25 answerable questions
of *Quincas Borba*, the only Portuguese book.

| Variant | Recall@5 | Recall@10 | MRR | nDCG@10 | Context precision |
| --- | --- | --- | --- | --- | --- |
| bm25_exact_spelling | 0.803 | 0.913 | 0.877 | 0.812 | 0.838 |
| bm25_historical_spelling | 0.833 | 0.952 | 0.896 | 0.838 | 0.853 |
| default_exact_spelling | 0.886 | 0.957 | 0.935 | 0.849 | 0.864 |
| default_historical_spelling | 0.886 | 0.957 | 0.935 | 0.849 | 0.864 |

- **Lexical search alone gains within noise.** Paired on the novel's 25 questions, the differences
  were:

  | Metric | Difference | 95% interval |
  | --- | --- | --- |
  | Recall@5 | +0.030 | −0.030 to +0.120 |
  | Recall@10 | +0.039 | −0.016 to +0.127 |
  | MRR | +0.019 | −0.019 to +0.059 |
  | nDCG@10 | +0.026 | −0.006 to +0.066 |
  | context precision | +0.014 | −0.028 to +0.068 |

  Recall@5 was chosen before the run to decide, and its interval includes zero.
- **Only two questions moved.** `factual_08` found its evidence, which it hadn't before. And
  `multi_section_02` lost a quarter of it: once folded, its "Sofia" matched the book's 347
  Sophias, a common word now, and those passages crowded one piece of evidence out of the top five.
  Most questions with an old-spelled word also have words that already match, such as Rubião, so
  they found their passages anyway.
- **The default configuration doesn't change at all.** All five metrics are the same, question by
  question: dense retrieval and the reranker already found those passages.
- **The English books come out identical** under both pairs of variants, as they must, since the
  setting applies only to Portuguese.
- **Retrieval reproduces.** `bm25_exact_spelling` matches the `bm25` variant of the Retrieval run
  above, 0.851 Recall@5 overall and 0.803 on the novel.

So the setting ships switched off, as the spec had settled beforehand for a gain within noise. It
still does what it was built for, matching 28 of 28 pairs with no collision among modern words
(`docs/decisions.md`). A larger Portuguese dataset, or questions written without the book's words
at hand, could show more.

## The quiz

The quiz was removed in v0.6.0 (`specs/006-remove-chapter-quiz`), so these runs are the record of
what it measured.

The Quiz tab's measurement (`specs/003-chapter-quiz`), on 2026-11-11, with gpt-oss:20b, on the same
machine and Ollama. Its experiment files are in `specs/003-chapter-quiz/benchmarks/`. Every run was
on the feature's uncommitted code, recorded as `753f205-dirty`. The six chapters are Capítulo 1, 3
and 6 of *História econômica global*, from the owner's copy, at 10, 17 and 20 questions, and
*Inheritance*, *CHAPTER V. APPLICATIONS.* and *CAPITULO L* at 14, 20 and 7: 88 questions a run, with
seed 0, so every run asks on the same passages with the same letters.

| Run | Prompt | Key the longest | Key the shortest | Right without the passage | Delivered |
| --- | --- | --- | --- | --- | --- |
| `quiz_20261111T130111197357Z` | round 1 | 0.852 | 0.057 | 0.852 | 1.000 |
| `quiz_20261111T131123067024Z` | round 2: five alike answers, the right one never the longest | 0.534 | 0.125 | 0.761 | 1.000 |
| `quiz_20261111T131922236657Z` | round 3: the wrong answers first | 0.875 | 0.080 | 0.841 | 1.000 |
| `quiz_models_20261111T132900247542Z` | round 2 again | 0.409 | 0.182 | 0.784 | 1.000 |
| `quiz_20261111T155628394801Z`, the final pass | round 2 | 0.455 | 0.204 | 0.670 | 1.000 |
| `quiz_models_20261111T160250850655Z` | round 2 | 0.534 | 0.193 | 0.761 | 1.000 |

- **Round 2 against round 1**, question by question: key the longest −0.318 (−0.420 to −0.216),
  right without the passage −0.091 (−0.182 to +0.000). Round 3 against round 1: +0.023 (−0.057 to
  +0.102), no difference. Round 2's prompt ships.
- **The same configuration four times** gave 0.534, 0.409, 0.455 and 0.534: runs vary by about
  0.1, since sampling on the GPU isn't exactly repeatable even with a seed.
- **What holds by construction**: every letter is the key in 0.18 to 0.22 of questions, and the
  questions come from the three thirds of their chapters in 0.33, 0.31 and 0.36.
- **Refusals in round 2**, over 88 questions: 4 unreadable, 1 blank field, 3 with the wrong number of
  wrong answers, 1 repeated option, 4 pointing to their passage, and 2 skips. The first question
  came after 2.8 s, and a quiz of 10 to 20 questions took 39 s on average.

**The reading of round 2.** Three readers, each an agent given FR-020's rubric and a third of the
questions, marked all 88 against their passages: 65 sound, **0.739**, against a target of 0.90.
The owner hasn't reviewed these marks yet: that comes with the key check's proof.

| Book | Flawed |
| --- | --- |
| *História econômica global* | 13 of 47 |
| *Think Python* | 1 of 14 |
| *On Liberty* | 4 of 20 |
| *Quincas Borba* | 5 of 7 |

By reason: the key not stated by the passage 16, an explanation beyond it 16, two defensible
options 6, a wrong key 1. Most give the author an argument the passage only reports ("it may be
said") or rejects, or, in the novel, misread who says what. One question said "ao fim do trecho",
which the reader now refuses.

**The key check's first try**, `quiz_check_20261111T133933416099Z`, on the 112 development cases of
`specs/003-chapter-quiz/key_cases.yaml` (27 flawed: the probe's 24 and round 2's 88):

| Checker | Flawed caught | Sound rejected |
| --- | --- | --- |
| gpt-oss:20b at `medium` | 12 of 27 | 2 of 85 |
| The comparator: the writer answering with the passage | 2 of 27 | – |

Development cases choose a wording and decide nothing. The owner left the proof on test cases
(FR-026, FR-027) to a later feature, so the check ships switched off, and SC-003 stands at 0.739.

## The Markdown books

On 2026-11-19 the library became Markdown-only (`specs/005-markdown-only`, v0.5.0). The dataset's
three books became the owner's conversions, made with MarkItDown and their PDF plugin, as
`books.yaml` records. Its questions carried over almost whole:
- **Two evidence quotes** were corrected to the Markdown text: `lexi-con`, which the PDF breaks
  and which appears nowhere else, and `n − 1`.
- **No chapter name changed**, and all 90 questions were kept.
- **The plugin was fixed first.** Its first conversion of *Think Python* turned Python comments
  into headings, and kept running heads and syllable hyphens (`docs/decisions.md`, Ingestion).

The retrieval experiment's default configuration (hybrid search, RRF, the Qwen3 reranker on the
CPU) ran twice, each in a fresh workspace:
- **On `main`'s code**, `6b187f0`, with the original PDF and EPUBs.
- **On the branch**, `f37a5bb`, with the Markdown books.

`devtools/compare_runs.py` paired the two by question, 75 pairs, none left out: every question's
evidence resolved to chunks in both runs. This is information, not a verdict, since the owner had
already decided the format. The books changed between the two runs along with the code that read
them, so a difference belongs to both.

| Metric | Originals | Markdown | Difference (95% interval) |
| --- | --- | --- | --- |
| Recall@5 | 0.891 | 0.899 | +0.008 (−0.011 to +0.032) |
| Recall@10 | 0.943 | 0.953 | +0.010 (+0.000 to +0.026) |
| MRR | 0.961 | 0.948 | −0.013 (−0.033 to +0.000) |
| nDCG@10 | 0.878 | 0.882 | +0.004 (−0.006 to +0.013) |
| Context precision | 0.914 | 0.911 | −0.004 (−0.023 to +0.013) |
| Context recall | 0.891 | 0.899 | +0.008 (−0.011 to +0.032) |

No interval leaves zero out, so there is no difference to name. Recall@10's and MRR's intervals
only touch it.

By book:
- ***Quincas Borba*** gave the same numbers on every question, from 454 chunks to 455.
- ***Think Python***, whose conversion changed most, went from 425 chunks to 369. Recall@5 went
  from 0.935 to 0.977, while MRR went from 0.980 to 0.940.
- ***On Liberty*** went from 176 chunks to 177, and its Recall@5 from 0.861 to 0.844.

Nine questions moved, seven of them *Think Python*'s:
- **Recall.** Two of its multi-section questions found all their evidence in the first five,
  from 0.400 and 0.571 to 1.000.
- **MRR.** Two questions found their first evidence second instead of first, so their MRR went
  from 1.0 to 0.5.
- **On Liberty.** `on_liberty_conceptual_01` lost Recall@5, from 1.000 to 0.571: its evidence
  moved from chunks 12–14 to 13–15, one chunk later, as a boundary shifted.

The branch's run was made twice, on `864a446` and `f37a5bb`, which differ only in the conversion
record's plugin commit. Both gave identical rows: retrieval is deterministic.

The results are `benchmarks/results/markdown_books_20261119T191912080372Z` (originals) and
`markdown_books_20261119T200845175135Z` (Markdown), outside the repository. The originals' run
records dataset `767e4cceb315…`, the Markdown run `cd57a42a6369…`, which is the dataset in
`specs/005-markdown-only/benchmarks/`.

## Matter that isn't the book's text

Ingestion no longer indexes Project Gutenberg's header and license, tables of contents or printed
indexes (`.specify/bugs/publisher-back-matter`, `docs/decisions.md`, Ingestion). The dataset's
books shrank: *On Liberty* from 177 chunks to 165, *Quincas Borba* from 455 to 443, and *Think
Python* from 369 to 317. Every evidence quote is still found.

On 2026-11-19, the retrieval experiment's default configuration ran twice, each in a fresh
workspace, on the same dataset (`cd57a42a6369…`) and books:
- **on `main`'s code**, `84f8bf1`;
- **on the fix**, uncommitted on top of it.

`devtools/compare_runs.py` paired them by question: 75 pairs, none left out.

| Metric | `main` | Fix | Difference (95% interval) |
| --- | --- | --- | --- |
| Recall@5 | 0.899 | 0.904 | +0.006 (+0.000 to +0.017) |
| Recall@10 | 0.953 | 0.953 | +0.000 (+0.000 to +0.000) |
| MRR | 0.948 | 0.954 | +0.007 (+0.000 to +0.020) |
| nDCG@10 | 0.882 | 0.887 | **+0.005 (+0.000 to +0.015)** |
| Context precision | 0.911 | 0.909 | −0.001 (−0.014 to +0.012) |
| Context recall | 0.899 | 0.904 | +0.006 (+0.000 to +0.017) |

nDCG@10's interval leaves zero out, barely. No question got worse, and four improved. Two of them
undo what the Markdown conversion had cost (above):
- **`think_python_multi_section_05`** got its MRR back, from 0.5 to 1.0, and its nDCG@10 went
  from 0.648 to 1.000.
- **`on_liberty_conceptual_01`** got its Recall@5 back, from 0.571 to 1.000.
- **The other two**, `think_python_multi_section_01` and `on_liberty_multi_section_04`, gained
  0.019 and 0.009 of nDCG@10.

The evidence is the same passages in both runs, renumbered where a dropped chapter came before
them. The rows don't record what was retrieved, so what outranked the evidence on `main` can't be
read. The removed tables of contents, index and license are the likely candidates, but that is
inferred, not read.

`main`'s run gave the same rows as the Markdown run above, every metric of every question, so
v0.6.0 left retrieval as it was. The results are `benchmarks/results/markdown_books_20261120T021742092846Z` (`main`) and
`markdown_books_20261120T022603129972Z` (the fix), outside the repository.

## What the rows retrieved

Each retrieval row also lists its ranking and its context by chunk ID, and
`devtools/compare_runs.py` shows what ranked above the evidence of each question that moved
(`specs/007-retrieval-rows`, `docs/decisions.md`, Evaluation). On 2026-11-20, two runs checked it
on the branch's commit, `c927603`, in a fresh workspace, with the dataset, the books and the models
of the fix's run above:
- **`markdown_books`**, the default configuration, gave the same rows as the fix's run: every
  score of every question, `relevant_chapters` and `relevant_chunks`, and the same `summary.csv`,
  byte for byte. Each row's six scores, computed again from the two lists it records, are its
  own, and each context is its ranking's first five. The rankings hold 1 to 29 chunks.
- **`no_reranking`**, the same configuration with reranking off, gave the comparison questions
  that moved. It is in `specs/007-retrieval-rows/benchmarks/experiments/`.

`devtools/compare_runs.py` paired the two by question: 75 pairs, none left out.

| Metric | Default | Reranking off | Difference (95% interval) |
| --- | --- | --- | --- |
| Recall@5 | 0.904 | 0.860 | **−0.044 (−0.094 to −0.003)** |
| Recall@10 | 0.953 | 0.928 | **−0.025 (−0.059 to −0.003)** |
| MRR | 0.954 | 0.864 | **−0.090 (−0.151 to −0.035)** |
| nDCG@10 | 0.887 | 0.832 | **−0.056 (−0.099 to −0.018)** |
| Context precision | 0.909 | 0.846 | **−0.063 (−0.125 to −0.008)** |
| Context recall | 0.904 | 0.860 | **−0.044 (−0.094 to −0.003)** |

Every interval leaves zero out. On the Markdown books, as on the originals in Retrieval above,
reranking clearly helps. 35 questions moved, and for each the comparison showed, in each run, the
ranks its evidence took and the chunks above them. Read against the rows, every one agreed. Two of
them, read by hand:
- **`quincas_borba_factual_02`**: with the reranker, its evidence, chunk 0070 of chapter XXXV,
  came first. Without it, it came sixth, below five chunks of three other chapters.
- **`think_python_conceptual_05`**: the reranker put chunk 0313 first, the passage just before its
  evidence in the same chapter, so its MRR was 0.5. Without the reranker, its evidence came first
  and second.

Without the reranker, two questions' evidence ranked below the first ten:
`quincas_borba_factual_06`'s came 18th, and `on_liberty_multi_section_02`'s 21st.

The fix's runs, in the section above, were written before the rows recorded their rankings, so
what outranked the evidence on `main` stays an inference. The results are
`benchmarks/results/markdown_books_20261120T120252852034Z` and
`no_reranking_20261120T120838819176Z`, outside the repository.

## Recommendations

The defaults stay as they are. These are what the results suggest changing, and what each change
would cost.

- **gpt-oss:20b stays the judge.** A new judge would have to pass the known-answer checks again.
- **bge-reranker-v2-m3 as the reranker.** It matched Qwen3-Reranker-0.6B in half the time. Both
  were timed on the GPU, though, and the default runs the reranker on the CPU: time it there first.
- **500-token chunks until generation says otherwise.** 800 finds more of the evidence, but by
  holding more text. A generation run at 800 would tell whether answers improve.
- **Two generation runs before trusting a faithfulness difference**, or a stronger judge. A
  single run can't tell a gap of 0.05 from the judge's own noise.

## Known limitations

- **The judge's noise**, described at the top: per-answer faithfulness means little.
- **The judge resolves names badly in the novel.** An answer that calls Palha by his first name,
  Christiano, or says what a letter's "eu" says of its writer, can lose its faithfulness even when
  the passage says exactly that.
- **The novel's old spelling.** *Quincas Borba* writes Sophia, Theophilo and Christiano, and the
  questions use the modern Sofia and Teófilo, as a reader would. `bm25.historical_spelling` matches
  those spellings, but ships switched off, since it gained within noise (see Historical spelling).
  Christiano isn't covered: ch → c isn't among the patterns, because modern Portuguese keeps ch in
  many words. Some modern variants of a name, such as Souza and Sousa, stay apart.
- **Abstention quality counts the marker**, so an honest "the text doesn't say" without it counts
  as an answer.
- **Each question searches only its own book.** Asked of the whole library after these runs,
  gpt-oss answered a trap it had refused in the benchmark, naming the daughter of Maria Benedicta
  "D. Fernanda", with a citation of a chapter that doesn't say so.
- **Six chapters** are too few for the summary rubric to separate models, and coverage favors
  longer summaries.
- **The embedding comparison also compares chunk sizes**, since each model's tokenizer counts the
  500 tokens: see Retrieval.
- **A publisher's pages without a heading are indexed as the book's.** Ingestion leaves out only
  what Gutenberg's markers or a heading set apart (`.specify/bugs/publisher-back-matter`). A
  catalog record, a copyright notice or an author's bio with no heading of its own stays in the
  chapter it runs into, where questions, in the Chat tab or with `ask`, and `search` can
  retrieve it, so the conversion has to remove it. Since 2026-11-19, the owner's conversion of
  *História econômica global* ends with the author's bio. It cuts the edition notes, the catalog
  record, the copyright, the table of contents and the advertisements that followed. The bio
  stays, as the owner chose, and is cited as "Lista de tabelas", the chapter it runs into.

## Changes these benchmarks led to

Running the experiments in full, and reading what they produced, found problems in the
application as well as in the benchmarks. `docs/decisions.md` has the detail of each.

- **Answers in the wrong language.** Told to answer "in the language of the question",
  gpt-oss:20b answered 4 of the 50 English questions in Spanish, and abstained in English on
  Portuguese ones. The prompt now names the question's language: on the same passages, answers
  in the wrong language fell from 14 to 1 in 180, and wrong abstentions from 9 to 3.
- **Abstentions shown as answers.** gpt-oss sometimes writes the no-evidence marker with a
  non-breaking hyphen, and another local model translated it once, as `[NO-EVIDÊNCIA]`. The
  application recognized neither. The command line also streamed gpt-oss's citations as `【1】`,
  unlike the finished answer.
- **Lost headings.** The PDF loader took 20 of *Think Python*'s section headings, such as
  "Glossary", for running heads, so each glossary went to the section before it. The extraction
  metric had reported full coverage.
- **A judge that failed quietly.** It lost 16 scores to gpt-oss leaving a JSON list unclosed,
  retried at temperature 0 with the same result, read the references after a summary as the
  model's own words, and asked the same relevance question three times.
- **Load times that timed the disk** on each model's first context size.
- **Summaries that couldn't be finished.** gpt-oss:20b merged partial summaries into texts nearly
  as long as their parts, whatever length it was asked for, and 2 of the 6 chapters ended in "too
  long to combine". Merges that don't condense now ask for half the length, and the two chapters
  completed 7 times in 7.
- **Portuguese summaries in English.** The summary prompts gave the book's language as its code,
  and told "Write in pt", gpt-oss and another local model summarized both Portuguese chapters in
  English. That model also kept the English headings it was asked to translate.
- **References in English.** Every summary of *Quincas Borba* in the local ensemble's runs,
  Portuguese throughout, ended under "References", which the application appends. The heading is
  now in the summary's language (`.specify/bugs/english-only-strings`).
- **Key points the judge couldn't use.** Those first written for *Quincas Borba* packed several
  details into each event, and the coverage judge gave a close summary the same 0.2 as a wrong
  one. Rewritten one event per point, they separate the two, 0.6 against 0.3.

## Reproducing

The experiments come from commit `c7bb785`, the dataset from
`specs/005-markdown-only/benchmarks/`, `no_reranking` from
`specs/007-retrieval-rows/benchmarks/`, and `generation`, `summarization` and `performance` from
`specs/014-one-local-llm/benchmarks/`. The dataset's three books are Markdown conversions, rebuilt
from their originals with the conversion `books.yaml` records, and checked against their checksums
before anything runs (README, Benchmarks). The app container has to be given them: no folder of the
host is mounted in it. The results stay in the container until copied out.

```bash
git archive c7bb785 benchmarks/experiments | tar -x           # the experiments
rm benchmarks/experiments/extraction.yaml                     # a kind that no longer exists
rm benchmarks/experiments/default_llm_*.yaml                  # a comparison that no longer exists
cp -r specs/005-markdown-only/benchmarks/. benchmarks/        # the dataset, and markdown_books.yaml
cp -r specs/007-retrieval-rows/benchmarks/. benchmarks/       # no_reranking.yaml
cp -r specs/014-one-local-llm/benchmarks/. benchmarks/        # generation, summarization, performance
# the three Markdown books into benchmarks/books, as books.yaml names them
docker compose cp -a benchmarks app:/app/
docker compose exec app book-rag pull-models --all          # gpt-oss:20b and both embedding models
docker compose exec app book-rag validate-benchmark         # checks the books' checksums first

make benchmark EXPERIMENT=markdown_books   # about 6 minutes, the default configuration
make benchmark EXPERIMENT=no_reranking     # seconds, in markdown_books' workspace
make benchmark EXPERIMENT=retrieval        # about 7 minutes, indexing four workspaces
make benchmark EXPERIMENT=historical_spelling  # about 2 minutes
make benchmark EXPERIMENT=performance
make benchmark EXPERIMENT=summarization
make benchmark EXPERIMENT=generation       # hours: about 35 s of judging per answer

docker compose cp app:/app/benchmarks/results benchmarks/
```

Retrieval is deterministic: two earlier runs agreed to four decimals. Generated text and the
judge's verdicts vary a little from run to run, even at a fixed seed, so judged scores won't repeat
exactly.

# Benchmark results

What the experiments in `benchmarks/experiments` found, from 2026-11-07 to 11, from 2026-11-19
to 20 for the Markdown books, and on 2026-12-06 and 07 for the ensembles. The result files are no
longer kept, and `benchmarks/` isn't in the repository: the experiments' last versions are in
commit `c7bb785`, except `no_reranking`'s, in `specs/007-retrieval-rows/benchmarks/`, and the
ensembles', in `specs/013-llm-ensemble/benchmarks/`. The dataset's, whose books became Markdown
in v0.5.0, is in `specs/005-markdown-only/benchmarks/`. So this page is the record of the runs. Until "The
Markdown books", every run read the original PDF and EPUBs. Every number in it comes from those
files, and `book-rag benchmark-report` showed each run with the paired comparisons quoted below.

The setup was an RTX 5060 Ti with 16 GB, a Ryzen 9 9950X3D, 60 GB of RAM and Ollama 0.40.15.
Models ran at the quantizations Ollama serves: MXFP4 for gpt-oss:20b, Q4_K_M for the others. The
dataset has 90 questions over three books, of which 75 can be answered from them, and the key points
of six chapters, two per book.

Extraction, retrieval and performance ran on commit `4fcd1cb`, generation on `f90a1b0` and
summarization on `826c977`. The commits in between changed the summarizer, the summary prompts
and the key points, none of which the other experiments use. The one after them, `c7dd6ac`,
recognizes a translated no-evidence marker: see Generation. Historical spelling ran on `608e9a4`,
on 2026-11-09, and the default LLM's confirmation on `f6f53a8`, the same day.

## How far to trust these numbers

- **The dataset is small.** Each comparison below went through a paired bootstrap (4,000
  resamples, 95% interval). A difference is called real only when its interval excludes zero, and
  most aren't.
- **The judge disagrees with itself.** gemma4:12b gave the same 75 answers, byte for byte, on
  both days, so every change in their scores is the judge's own. A single answer's faithfulness
  moved by 0.13 on average, and went from 0 to 1 for two of them. Correctness moved by 0.06 and
  relevance by 0.05. The average over the run moved by 0.03. So only averages over a whole run
  mean much, and faithfulness by book, over 25 answers, means little.
- **The judge is also a candidate.** gpt-oss:20b scores every model's answers, its own included.
  It passed checks on cases with known answers before these runs, but a judge can still prefer
  its own way of writing.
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

## Generation

The four models answered the 90 questions from the same retrieved passages, those of the default
configuration, and gpt-oss:20b judged them all. Faithfulness, correctness and relevance are
RAGAS's, over the answers that didn't abstain. Generation speed is the median over the run.

| Model | Faithfulness | Correctness | Relevance | Citation accuracy | Abstention quality | Wrong abstentions | Generation t/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-oss:20b (default) | 0.813 | 0.706 | 0.783 | 0.944 | 0.956 | 3 | 95 |
| gemma4:12b | 0.894 | 0.702 | 0.771 | 0.987 | 0.978 | 0 | 99 |
| qwen3.5:9b | 0.837 | 0.647 | 0.764 | 0.947 | 0.978 | 0 | 71 |
| qwen3:14b | 0.790 | 0.721 | 0.786 | 0.973 | 0.978 | 1 | 44 |

- **The four are close.** Paired with gpt-oss, two differences exclude zero: gemma4's faithfulness
  (+0.090, from +0.012 to +0.174) and qwen3.5's correctness (−0.054, from −0.098 to −0.012).
  Neither is safe from the judge's noise. An interrupted run the day before, with the same
  question-answering code, had gemma4 ahead on faithfulness by only 0.011. Take it as a direction,
  and qwen3.5's lower correctness as a hint.
- **Every answer was in the question's language**, for every model. With the old prompt, a probe
  on the same passages had 14 of 180 gpt-oss answers in the wrong one.
- **gpt-oss abstains when it holds part of the answer.** Its three wrong abstentions, all on
  *Quincas Borba*, had half or more of the evidence in front of them, as had four of its five in
  the interrupted run. It says what the passages contain, under the no-evidence marker, instead of
  answering that part, as the prompt asks. The other models didn't do this once. qwen3:14b's one
  abstention was right: retrieval brought none of the evidence.
- **Abstention quality counts the marker, not honesty.** Each model "answered" one or two of the
  15 questions the books can't answer. Five of those six replies said plainly that the text
  doesn't tell, only without the marker, or, once, with gemma4's translation of it, which the
  application didn't recognize until `c7dd6ac`. The sixth was a real error: qwen3:14b had Rubião
  travel to Barbacena by tilbury, a carriage the passages mention for a ride along the beach.
- **Questions across sections are the hardest for every model**, with correctness from 0.48 to
  0.59 against 0.71 to 0.80 for factual ones. Retrieval brings only 64% of their evidence.
- **gemma4 and gpt-oss write fastest**, and gemma4 needs 9.2 GB of VRAM against 12.5 GB. gpt-oss
  reads prompts more than twice as fast: see Performance.

The run took 3 h 43 min, slowed by checks run alongside its scoring: without them, the
interrupted run took about 36 s per question, almost all of it scoring.

## Summarization

Each model wrote a `standard` summary (about 500 words) of the six chapters, and gpt-oss:20b
judged them against the chapters' key points and passages. Argument coverage is the share of key
points the judge found. The four rubric criteria run from 1 to 5, scaled to 0 to 1.

| Model | Argument coverage | Concepts | Consistency | Coherence | Completeness | Traceability | Words | Seconds |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-oss:20b (default) | 0.543 | 0.792 | 0.833 | 0.833 | 0.792 | 0.922 | 758 | 104 |
| gemma4:12b | 0.665 | 0.917 | 0.792 | 0.750 | 0.708 | 0.967 | 633 | 35 |
| qwen3.5:9b | 0.709 | 0.833 | 0.792 | 0.792 | 0.792 | 0.961 | 1050 | 51 |
| qwen3:14b | 0.313 | 0.792 | 0.708 | 0.792 | 0.625 | 0.933 | 536 | 51 |

Every model summarized every chapter from all of its chunks, and in the book's language.

- **qwen3:14b covers least**, in this run and the one before: it names the chapter's topics
  without saying what the chapter claims about them. Its difference from gpt-oss excludes zero
  (−0.230, from −0.444 to −0.004), as does qwen3.5's in the other direction (+0.167, from +0.014
  to +0.333), which comes mostly from the novel.
- **The other three are close on the English chapters**, whose key points were the same in both
  runs: 0.708 to 0.750 here, 0.604 to 0.771 in the run before, with the order changing. A
  chapter's coverage moved by 0.08 to 0.19 between runs, as much as the gaps between models.
- **gpt-oss is weak on the novel**: 0.211 against 0.578 for gemma4 and 0.628 for qwen3.5. Read
  closely, its summary of CAPITULO L has Palha say what Sophia says, and leaves out the debt, the
  wine and the ending. The judge's low score is right.
- **qwen3.5's lead is partly length.** It wrote about 1,050 words for a 500-word target, and more
  words hold more key points. Its summaries are also the most detailed to read, with a few
  garbled sentences.
- **The rubric separates little.** Six chapters on a five-point scale give steps of 0.04, and
  most of its differences are within noise. gemma4's concepts (+0.125, from +0.042 to +0.208)
  are the one that isn't. It also gave gpt-oss's wrong summary of CAPITULO L 0.75 for consistency.
- **gpt-oss is the slowest**, at 104 s a chapter against 35 s for gemma4. Its replies overrun
  their limits, so its batches are redone in halves and its merges take several rounds: 9.8 steps
  a chapter, against 3.5.

## Performance

The median of three runs after a cold start and a warm-up, generating up to 256 tokens from four
passages of *On Liberty*. All four models ran entirely on the GPU at both context sizes.

| Model | Context | Quantization | Load (s) | First token (s) | Prompt t/s | Generation t/s | Total (s) | Peak VRAM (MB) | VRAM over idle (MB) | RAM over idle (MB) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-oss:20b | 8K | MXFP4 | 2.3 | 0.31 | 5156 | 96.1 | 2.03 | 12987 | 12546 | 793 |
| gpt-oss:20b | 16K | MXFP4 | 2.3 | 0.31 | 5161 | 95.8 | 2.04 | 13187 | 12746 | 903 |
| gemma4:12b | 8K | Q4_K_M | 2.5 | 0.67 | 2153 | 102.0 | 1.89 | 9599 | 9158 | 4364 |
| gemma4:12b | 16K | Q4_K_M | 2.5 | 0.67 | 2152 | 101.9 | 1.88 | 9759 | 9318 | 4142 |
| qwen3.5:9b | 8K | Q4_K_M | 1.6 | 0.42 | 3338 | 71.2 | 4.01 | 7091 | 6650 | 1446 |
| qwen3.5:9b | 16K | Q4_K_M | 1.6 | 0.42 | 3335 | 71.1 | 4.02 | 7363 | 6922 | 1408 |
| qwen3:14b | 8K | Q4_K_M | 1.9 | 0.70 | 1996 | 44.0 | 3.15 | 10665 | 10224 | 1250 |
| qwen3:14b | 16K | Q4_K_M | 1.9 | 0.70 | 1995 | 43.9 | 3.16 | 11961 | 11520 | 1429 |

- gemma4:12b and gpt-oss:20b write fastest, at about 100 tokens per second. qwen3.5:9b writes
  at 71, and qwen3:14b at 44.
- gpt-oss reads a prompt fastest, at about 5,200 tokens per second against 2,000 to 3,300 for
  the others: it is a mixture of experts, and only part of it runs for each token.
- Doubling the context to 16K costs gpt-oss 200 MB of VRAM and qwen3:14b 1.3 GB. gpt-oss takes
  the most memory, 12.5 GB of the 16. The defaults leave the GPU to the LLM, with the reranker and
  query embeddings on the CPU.
- Total time isn't comparable across models, since each writes a different amount: compare the
  rates. Loads take 1.6 to 2.5 s, from the system's file cache. From disk they take longer.

## Default LLM

gpt-oss:20b and gemma4:12b were compared again, under a rule written before the runs in
`specs/002-gemma4-default-llm` (FR-002). The verdict and the reading, case by case, are in that
directory. The runs:
- **Commit and date**: `f6f53a8`, on 2026-11-09, with Ollama 0.40.15 and dataset
  `767e4cceb315`.
- **Digests**: gemma4:12b `6114515d63c1`, gpt-oss:20b `f38aa0c53da5`, qwen3-embedding:0.6b
  `ac6da0dfba84`.
- **Generation**: `default_llm_generation_20261109T041359173775Z`, 1 h 47 min.
- **Summarization**: `default_llm_summarization_20261109T060210125028Z`, 20 min.
- **The probe**: `default_llm_probe_20261109T062308173324Z`, 17 min.
  - Its own record has only the Ollama version and the digests. The script now writes everything a
    benchmark's `results.json` holds, but this probe ran before that.
  - It ran right after the summarization run, in the same `app` and `ollama` containers, neither
    restarted in between. That run's `results.json` holds the hardware, Python, packages and
    configuration they shared.
  - The dataset's checksum, recomputed, is still `767e4cceb315`: `benchmarks/datasets` last
    changed in `826c977`, before both runs.

Both runs had only these two models, with gpt-oss judging as in the experiments above. **gpt-oss:20b
stays the default**: see `docs/decisions.md`.

| Model | Faithfulness | Correctness | Relevance | Citation accuracy | Abstention quality | Wrong abstentions | Generation t/s |
| --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-oss:20b (default) | 0.809 | 0.677 | 0.789 | 0.919 | 0.989 | 1 | 94 |
| gemma4:12b | 0.858 | 0.699 | 0.767 | 0.987 | 0.989 | 0 | 99 |

| Model | Argument coverage | Concepts | Consistency | Coherence | Completeness | Traceability | Seconds | Steps |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| gpt-oss:20b (default) | 0.518 | 0.917 | 0.917 | 0.875 | 0.750 | 0.899 | 48.6 | 4.8 |
| gemma4:12b | 0.683 | 0.875 | 0.833 | 0.917 | 0.792 | 0.971 | 35.1 | 3.5 |

gemma4's difference from gpt-oss, with its 95% interval, on the rule's metrics:

| Metric | Difference | Metric | Difference |
| --- | --- | --- | --- |
| Faithfulness | +0.053 (−0.020 to +0.134) | Argument coverage | +0.166 (−0.019 to +0.337) |
| Correctness | +0.022 (−0.020 to +0.063) | Concepts | −0.042 (−0.208 to +0.208) |
| Relevance | −0.021 (−0.054 to +0.011) | Consistency | −0.083 (−0.333 to +0.167) |
| Citation accuracy | **+0.068 (+0.014 to +0.135)** | Coherence | +0.042 (+0.000 to +0.125) |
| Language consistency | +0.000 (+0.000 to +0.000) | Completeness | +0.042 (+0.000 to +0.125) |
| Abstention quality | +0.000 (−0.033 to +0.033) | Traceability | **+0.072 (+0.015 to +0.134)** |
| Multi-section correctness | −0.058 (−0.155 to +0.047), 13 pairs | Seconds per summary | −13.5 (−33.4 to +2.1) |
| | | Steps per summary | −1.33 (−3.33 to +0.00) |

- **Nothing is worse for gemma4**, and two differences favor it: citation accuracy, and the
  traceability of its summaries.
- **The speed win didn't hold.** gemma4 took the same steps on every chapter in all three runs:
  1, 1, 3, 3, 8 and 5. gpt-oss took 9, 13 and 20 steps for "Inheritance" in its three, as its
  replies overran their limits more or less often. Its 104 s a chapter in Summarization above was
  its slowest run. Here it took 48.6 s.
- **The novel is still gemma4's**: 0.633 coverage against 0.261.

**The reading.** Two kinds of output were read against their passages, in both models:
- the 15 multi-section answers;
- the summaries the judge scored 0.5 or lower for gemma4, here and in the two earlier runs, with
  the two `analytical` summaries of the probe.

Answers or summaries with each error kind:

| Error kind | Answers, gpt-oss | Answers, gemma4 | Summaries, gpt-oss | Summaries, gemma4 |
| --- | --- | --- | --- | --- |
| Unsupported claim | 9 | 1 | 4 | 2 |
| Misattribution | 4 | 1 | 1 | 0 |
| Part left unanswered | 3 | 3 | – | – |
| Abstention with evidence | 1 | 0 | – | – |
| False citation | 4 | 0 | – | – |
| With any error | 10 of 15 | 5 of 15 | 4 of 6 | 2 of 6 |

- **Only one error is gemma4's alone**: a part left unanswered, in `on_liberty_multi_section_02`.
  The rule's thresholds are 3 answers or 2 summaries.
- **Summary citations are the application's lookup**, not the model's, so they aren't counted.
- **The judge's consistency score disagreed with the reading.** It gave gemma4 0.5 on four
  *Think Python* summaries with no error found, and gpt-oss 1.0 on two with several.
- **gpt-oss credited W. L. Courtney's introduction to Mill**, in two answers. Its passages reach
  the model titled only "II." or "III.".

**The probe**, through the application's services, on the benchmark workspace:

| Finding | gpt-oss:20b | gemma4:12b |
| --- | --- | --- |
| The whole-library trap answered | 0 of 3 | 0 of 3 |
| Abstentions shown as answers, in Spanish, French, German, Italian | 0, 0, 0, 0 | 2, 2, 4, 0 |
| Replies not in the language asked for, of 60 | 1 | 15 |
| The `analytical` summary of "Inheritance" | finished, English, 7 steps | finished, English, 3 steps |
| Largest undercount of a whole prompt, against the 819-token margin | 75, steady | 277 |
| Median wait for the first visible word | 0.64 s | 0.32 s |

- **gemma4's unmarked abstentions decided it.** Each of the 8 says what the passages do contain,
  then that they don't answer. The application only sees an answer. The same happened once in
  Portuguese and once in English in the generation run.
- **gemma4 shows the first word sooner**, though gpt-oss reads prompts faster: gpt-oss reasons
  first.

## The marker rule, reworded

Two rewordings of the answering prompt's no-evidence rule were tried against gemma4's unmarked
abstentions (`.specify/bugs/unmarked-abstentions/`). Neither was kept: `docs/decisions.md` says
why. The runs used the same Ollama, digests and dataset as the confirmation above, on 2026-11-09:
- **Generation**: `default_llm_generation_20261109T125707928285Z`, 1 h 37 min, from `7b7e64c` with
  the first rewording. Its `results.json` doesn't record the prompt.
- **The probe**: `default_llm_probe_20261109T143458804914Z`, 18 min, with the first rewording.
- **Replays**: the 90 questions' answers without the judge, on the confirmation run's contexts
  and seed, for the original prompt and the second rewording. Replayed, the original prompt gave
  the confirmation run's abstentions on all 180 answers. The replays aren't kept.

| Prompt | Model | Wrong abstentions | Unanswerable abstained | Abstention quality |
| --- | --- | --- | --- | --- |
| Original | gpt-oss:20b | 1 | 15 of 15 | 0.989 |
| Original | gemma4:12b | 0 | 14 of 15 | 0.989 |
| Original, replayed | qwen3.5:9b | 0 | 13 of 15 | 0.978 |
| First rewording | gpt-oss:20b | 22 | 15 of 15 | **0.756** |
| First rewording | gemma4:12b | 2 | 15 of 15 | 0.978 |
| Second rewording, replayed | gpt-oss:20b | 9 | 14 of 15 | 0.889 |
| Second rewording, replayed | gemma4:12b | 2 | 12 of 15 | 0.944 |
| Second rewording, replayed | qwen3.5:9b | 2 | 15 of 15 | 0.978 |

- **gpt-oss's abstention quality fell by 0.233** (−0.322 to −0.144) with the first rewording. No
  other metric moved by an interval excluding zero, except gpt-oss's multi-section correctness,
  +0.091 (+0.007 to +0.167). That rise counts only the 11 answers it still gave, out of 15.
- **The probe**, with the first rewording:
  - Abstentions shown as answers in Spanish, French, German and Italian fell from 2, 2, 4, 0 to
    1, 0, 2, 0 for gemma4.
  - gpt-oss's stayed at none. It answered one unanswerable question in Spanish from general
    knowledge, which it hadn't before.

## The abstention check

gemma4:12b and qwen3.5:9b now read each reply without the marker again, for an abstention in
words (`check_abstentions`, see `docs/decisions.md`). The answering prompt didn't change, so no
full generation run was made.
- **The check over existing replies.** The benchmark's seed is fixed, so the replies of these runs
  are the ones a new run would get. Each model read its own unmarked replies. The answerable
  replies taken for abstentions are listed with their `evidence_in_context`.

  | Run, model | Unanswerable abstained | Answerable taken for abstentions | Abstention quality | Median seconds per check |
  | --- | --- | --- | --- | --- |
  | `default_llm_generation_20261109T041359173775Z`, gemma4 | 14 → 15 of 15 | `on_liberty_multi_section_01` (0.2), and `think_python_multi_section_05` (0.57) under one load | 0.989 → 0.989, or 0.978 under that load | 0.26 |
  | `generation_20261108T175100527075Z`, qwen3.5 | 13 → 15 of 15 | `quincas_borba_conceptual_05` (0.0), `quincas_borba_factual_09` (1.0, ambiguous) | 0.978 → 0.978 | 0.18 |

  The metric counts an abstention after a retrieval miss as wrong, so what the check gains on
  unanswerable questions doesn't show in it.
- **The probe**: `default_llm_probe_20261109T161109798344Z`, from `ebd39f5` with the check, on
  2026-11-09, against `default_llm_probe_20261109T062308173324Z`.
  - **gemma4's abstentions shown as answers**: 0 of 60, down from 8. In Spanish, French, German
    and Italian: 0, 0, 0, 0, down from 2, 2, 4, 0.
  - **gpt-oss**, which runs no check, stayed at 0 of 60.
  - **The whole-library question with an answer** was answered in all three runs by both models,
    and the trap was refused in all three.
  - **The wait for the first visible word didn't change**: gemma4's median was 1.12 s on the
    unanswerable questions, against 1.14 s before. The check runs after the reply.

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
| `quiz_models_20261111T132900247542Z`, gpt-oss | round 2 again | 0.409 | 0.182 | 0.784 | 1.000 |
| `quiz_models_20261111T132900247542Z`, gemma4:12b | round 2 | 0.000 | 0.966 | 0.659 | 1.000 |
| `quiz_20261111T155628394801Z`, the final pass | round 2 | 0.455 | 0.204 | 0.670 | 1.000 |
| `quiz_models_20261111T160250850655Z`, gpt-oss | round 2 | 0.534 | 0.193 | 0.761 | 1.000 |
| `quiz_models_20261111T160250850655Z`, gemma4:12b | round 2 | 0.000 | 0.966 | 0.659 | 1.000 |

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
- **gemma4:12b** delivered every question too. Against gpt-oss, question by question in the
  final pass: key the longest −0.534 (−0.636 to −0.432), the shortest +0.773 (+0.682 to +0.864),
  first question +5.5 s (+0.3 to +15.0). Its right answer is the shortest option almost always,
  which gives it away as much as the longest.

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
| gemma4:12b | 11 of 27 | 2 of 85 |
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

## Ensembles

`specs/013-llm-ensemble` compared a panel of `gemma4:12b` and `qwen3.5:9b`, with `gpt-oss:20b`
synthesizing, against each of the three models alone. Every variant ran at a 16K window, and
`gpt-oss:20b` judged, as in Generation and Summarization. The rule was fixed before the runs: the
README may say that the ensemble answers or summarizes better than `gpt_oss_20b`, its synthesizer
alone, only when at least one of the kind's metrics is better, by an interval that excludes zero,
and none is worse. The comparisons with the members go through the judge's own model, which wrote
every synthesis, so they favor the ensemble and are read that way. The members' replies are the
single variants' own (`shared` in the result), so comparing the ensemble with its members compares
the synthesis alone.
- **Commit and date**: the branch's code before its first commit, on `25bc1d8`, recorded as
  `v0.12.0-dirty`, on 2026-12-06 and 07, with Ollama 0.40.15 and dataset `cd57a42a6369`.
- **Digests**: gemma4:12b `6114515d63c1`, gpt-oss:20b `f38aa0c53da5`, qwen3.5:9b `56671c2ab938`,
  qwen3-embedding:0.6b `ac6da0dfba84`.
- **Generation**: `ensemble_generation_20261206T204648933383Z`, 3 h 19 min.
- **Summarization**: `ensemble_summarization_20261207T000531154524Z`, 42 min.
- **Before them**: a sample of each, with `--limit 1`. A copy of the generation experiment whose
  panel named `claude-opus-5-5` was refused before anything ran: "Variant ensemble:
  claude-opus-5-5 has no profile in llm_profiles. Benchmarks run local models only."

**Answers.** The judge produced no answer relevance for any row, in any variant: RAGAS failed
with "Event loop is closed" (bead `iss-9bq`, older than this feature). So relevance is left out,
and the other five metrics decide.

| Variant | Faithfulness | Correctness | Citation accuracy | Language consistency | Abstention quality |
| --- | --- | --- | --- | --- | --- |
| gpt_oss_20b | 0.818 (71) | 0.725 (71) | 0.901 (71) | 1.000 | 0.956 |
| gemma4_12b | 0.825 (73) | 0.714 (73) | 0.973 (73) | 1.000 | 0.978 |
| qwen3_5_9b | 0.797 (73) | 0.677 (73) | 0.986 (73) | 1.000 | 0.978 |
| ensemble | 0.829 (73) | 0.716 (73) | 0.973 (73) | 0.944 | 0.978 |

| Compared with gpt_oss_20b | Faithfulness | Correctness | Citation accuracy | Language consistency | Abstention quality |
| --- | --- | --- | --- | --- | --- |
| gemma4_12b | −0.010 (−0.097 to +0.069) | −0.004 (−0.052 to +0.043) | **+0.072 (+0.014 to +0.145)** | 0 | +0.022 (−0.033 to +0.078) |
| qwen3_5_9b | −0.010 (−0.084 to +0.064) | −0.043 (−0.091 to +0.003) | **+0.086 (+0.029 to +0.157)** | 0 | +0.022 (−0.022 to +0.067) |
| ensemble | +0.014 (−0.075 to +0.103) | −0.007 (−0.052 to +0.040) | +0.071 (0.000 to +0.143) | **−0.056 (−0.111 to −0.011)** | +0.022 (−0.022 to +0.067) |

- **By the rule, the ensemble doesn't answer better than `gpt-oss:20b` alone.** No metric is
  better: citation accuracy's interval reaches zero, while each member's own clears it. One metric
  is worse.
- **The language lost was the app's own sentence.** All five losses are *Quincas Borba*'s
  unanswerable questions, on which both members abstained, in Portuguese. The answer was then
  FR-012's fixed sentence, in English. The sentence is now written in the language the members
  were asked to answer in (`docs/decisions.md`, Ensembles). Replayed over the run's 16 rows where
  every member abstained, which no model wrote, language consistency is 1.000, no different from
  `gpt_oss_20b`'s, and nothing else changes. So the verdict stands: no better.
- **Outcomes.** 74 answers were synthesized. In 16, every member abstained: the 15 unanswerable
  questions and `on_liberty_multi_section_04`, which `gpt-oss:20b` alone answered with
  faithfulness 0.56 and correctness 0.37. No member failed. The one other abstention,
  `quincas_borba_conceptual_05`, was the synthesizer's: it set gemma's answer aside, as
  `gpt-oss:20b` alone abstained, and the evidence hadn't been retrieved.
- **No sign of order or length bias.** Where the two answers differed, the synthesis was closer
  to the one shown first in 35 of 61 questions, and to the longer one in 29 of 61.
- **Length beside its members'.** Without its citation numbers, a synthesis ran a median of 158
  words, between gemma's 133 and qwen's 177, and about as long as the mean of its two drafts, a
  median ratio of 1.02. It was longer than both drafts in 24 of the 72 questions both members
  answered, and shorter than both in 14.
- **Right answers it lost.** In two questions, a member scored at least 0.7 for correctness and the
  synthesis 0.3 or more below it:
  - `think_python_conceptual_02`: the synthesis says what both members said, quoting the same
    sentences, and scored 0.32 against their 0.91 and 0.84. That is the judge's noise, not a lost
    answer.
  - `quincas_borba_conceptual_04`, 0.65 against gemma's 0.97: the synthesis, below, that dropped
    both members' citations and added a reading the passage doesn't give.

  No other synthesis scored below a member that the judge scored right.
- **Against its members.** The synthesis's correctness was above both members' in 33 of 72
  questions, and below both in 18. Its faithfulness was above both in 15, and below both in 14.
  Paired, its correctness was +0.040 over `qwen3.5:9b`'s (+0.0005 to +0.080), and no different
  from `gemma4:12b`'s. That comparison goes through the judge's model.
- **What the zeros were.** The synthesis's faithfulness was 0 four times:
  - `on_liberty_factual_09` and `on_liberty_chapter_specific_01` follow members that the judge
    scored 0.75 to 1.0, so their zeros are the judge's noise.
  - `quincas_borba_factual_09` is word for word `gpt-oss:20b`'s own answer, which also scored 0:
    it names Palha where the passage says Christiano (Known limitations).
  - `quincas_borba_multi_section_05` is a real overreach: a table of four homes, from passages
    that name two moves, where `gpt-oss:20b` alone abstained.

  One synthesis, `quincas_borba_conceptual_04`, dropped both members' citations and added a reading
  that the passage doesn't give.
- **Cost.** An ensemble answer read a median of 6,595 tokens and generated 577, against 2,084 and
  170 for `gpt-oss:20b` alone. The synthesis alone took a median of 3.4 s, 7.5 s at most, after
  members that took a median of 2.4 s, gemma, and 3.8 s, qwen. These are lower bounds for the
  ensemble, and for `gemma4:12b` and `qwen3.5:9b` alone: the run counted each answer's own tokens
  and time, not those of the reply check that both models' profiles add to an answer, and that
  their provider bills too. `gpt-oss:20b` checks no reply, so its figures are whole. The rows count
  the check since, and the run wasn't repeated for it.

**Summaries.** Chunks covered was 1.000 for every variant, and the rule leaves it out. The judge
scored no rubric for `qwen3.5:9b`'s summary of *On Liberty*'s chapter II, which is left out.

| Variant | Argument coverage | Concept preservation | Factual consistency | Coherence | Completeness | Citation traceability |
| --- | --- | --- | --- | --- | --- | --- |
| gpt_oss_20b | 0.518 | 0.917 | 0.917 | 0.958 | 0.833 | 0.858 |
| gemma4_12b | 0.611 | 1.000 | 0.917 | 0.958 | 0.875 | 0.971 |
| qwen3_5_9b | 0.609 | 0.850 (5) | 0.850 (5) | 0.800 (5) | 0.700 (5) | 0.910 |
| ensemble | 0.665 | 1.000 | 1.000 | 0.917 | 0.917 | 0.962 |

| Compared with gpt_oss_20b | Argument coverage | Concept preservation | Factual consistency | Coherence | Completeness | Citation traceability |
| --- | --- | --- | --- | --- | --- | --- |
| gemma4_12b | +0.094 (−0.064 to +0.269) | +0.083 (0.000 to +0.167) | 0.000 (−0.125 to +0.125) | 0.000 (−0.125 to +0.125) | +0.042 (0.000 to +0.125) | **+0.113 (+0.024 to +0.210)** |
| qwen3_5_9b | +0.092 (−0.042 to +0.231) | −0.050 (−0.200 to +0.100) | −0.050 (−0.200 to +0.100) | **−0.150 (−0.250 to −0.050)** | −0.100 (−0.200 to 0.000) | +0.052 (−0.029 to +0.167) |
| ensemble | **+0.147 (+0.042 to +0.256)** | +0.083 (0.000 to +0.167) | +0.083 (0.000 to +0.167) | −0.042 (−0.167 to +0.083) | +0.083 (−0.083 to +0.208) | **+0.104 (+0.011 to +0.208)** |

- **By the rule, the ensemble summarizes better than `gpt-oss:20b` alone.** Argument coverage and
  citation traceability are better, by intervals that exclude zero, and no metric is worse.
- **What that rests on.** The dataset's six chapters are too few to separate models (Known
  limitations). Most of the gain is in *Quincas Borba*'s two chapters:
  - Alone, `gpt-oss:20b` covered 0.22 and 0.30 of their key points, and the ensemble 0.56 and
    0.60, near `gemma4:12b`'s 0.67 and 0.50.
  - The citation traceability of those summaries rose from 0.78 and 0.64 to 1.00 and 0.96.

  That is the novel that `gpt-oss:20b` summarizes poorly and gemma4 well (Recommendations).
- **Against its members.** No metric differs from `gemma4:12b`'s. Against `qwen3.5:9b`, concept
  preservation, +0.150 (+0.050 to +0.250), and completeness, +0.200 (+0.050 to +0.350), are
  better, on the five chapters the judge scored for qwen. Both comparisons go through the judge's
  model.
- **Not length.** Without its references, a synthesis ran a median of 675 words, the same as
  `gpt-oss:20b`'s 676, and between its members', 647 for gemma's and 837 for qwen's. It was shorter
  than both drafts in *On Liberty*'s chapters II and V, longer than both in *Quincas Borba*'s
  chapter L, by about 60 words, and between them in the other three.
- **What each synthesis kept.**
  - Every synthesis kept the type's seven sections, in the book's language, cited by lookup, and
    mentioned no draft.
  - The synthesizer read the chapter in four of the six. *On Liberty*'s chapters II and V didn't
    fit beside the summaries, so those two were written from the summaries alone.
  - Each synthesis was closer to gemma's summary in five of six chapters, and gemma's was shown
    first in four: six chapters can't tell position from model.
  - qwen's summary of chapter V ran 2,533 words with six of the seven sections. Its length and the
    missing section didn't carry over: the synthesis ran 671 words, with all seven.
- **Cost.** Over the six chapters, the ensemble read 170,531 tokens and generated 38,495, against
  101,132 and 28,187 for `gpt-oss:20b` alone. Each synthesis took 12 to 15 s after its members.

## Recommendations

The defaults stay as they are. These are what the results suggest changing, and what each change
would cost.

- **gemma4:12b as the default LLM: not yet.**
  - It matched gpt-oss's correctness and relevance, never abstained with evidence in front of it,
    was ahead on faithfulness in both runs, and summarized the novel far better (0.578 against
    0.211).
  - It writes slightly faster, and needs 3.4 GB less VRAM.
  - Against it: gpt-oss reads prompts 2.4 times as fast, so its first token comes in 0.31 s
    against 0.67 s.
  - The confirmation in Default LLM kept gpt-oss. gemma4 leaves out the no-evidence marker in some
    abstentions in other languages, and its speed win didn't repeat. `docs/decisions.md` has why,
    and what would reopen it.
  - gpt-oss should stay the judge either way: a new judge would have to pass the known-answer
    checks again.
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
  non-breaking hyphen, and gemma4 translated it once, as `[NO-EVIDÊNCIA]`. The application
  recognized neither. The command line also streamed gpt-oss's citations as `【1】`, unlike the
  finished answer.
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
  and told "Write in pt", gpt-oss and qwen3.5 summarized both Portuguese chapters in English.
  qwen3.5 also kept the English headings it was asked to translate.
- **References in English.** Every summary of *Quincas Borba* in the ensemble's runs, Portuguese
  throughout, ended under "References", which the application appends. The heading is now in
  the summary's language (`.specify/bugs/english-only-strings`).
- **Key points the judge couldn't use.** Those first written for *Quincas Borba* packed several
  details into each event, and the coverage judge gave a close summary the same 0.2 as a wrong
  one. Rewritten one event per point, they separate the two, 0.6 against 0.3.

## Reproducing

The experiments come from commit `c7bb785`, the dataset from
`specs/005-markdown-only/benchmarks/`, `no_reranking` from
`specs/007-retrieval-rows/benchmarks/`, and the two ensembles from
`specs/013-llm-ensemble/benchmarks/`. The dataset's three books are Markdown conversions, rebuilt
from their originals with the conversion `books.yaml` records, and checked against their checksums
before anything runs (README, Benchmarks). The app container has to be given them: no folder of the
host is mounted in it. The results stay in the container until copied out.

```bash
git archive c7bb785 benchmarks/experiments | tar -x
rm benchmarks/experiments/extraction.yaml
cp -r specs/005-markdown-only/benchmarks/. benchmarks/
cp -r specs/007-retrieval-rows/benchmarks/. benchmarks/
cp -r specs/013-llm-ensemble/benchmarks/. benchmarks/
# the three Markdown books into benchmarks/books, as books.yaml names them
docker compose cp -a benchmarks app:/app/
docker compose exec app book-rag pull-models --all          # every candidate model
docker compose exec app book-rag validate-benchmark         # checks the books' checksums first

make benchmark EXPERIMENT=markdown_books   # about 6 minutes, the default configuration
make benchmark EXPERIMENT=no_reranking     # seconds, in markdown_books' workspace
make benchmark EXPERIMENT=retrieval        # about 7 minutes, indexing four workspaces
make benchmark EXPERIMENT=historical_spelling  # about 2 minutes
make benchmark EXPERIMENT=performance      # about 3 minutes
make benchmark EXPERIMENT=summarization    # about 45 minutes
make benchmark EXPERIMENT=generation       # about 3.5 hours
make benchmark EXPERIMENT=ensemble_summarization  # about 40 minutes
make benchmark EXPERIMENT=ensemble_generation     # about 3.3 hours

docker compose cp app:/app/benchmarks/results benchmarks/
```

The default LLM's confirmation has its own experiments and a script that records what the runner
doesn't. [quickstart.md](../specs/002-gemma4-default-llm/quickstart.md) has every step:

```bash
dl() { docker compose exec -T app python - "$@" < devtools/default_llm.py; }

dl preflight benchmarks/experiments/default_llm_generation.yaml --like <run> --dataset-like <run>
make benchmark EXPERIMENT=default_llm_generation          # about 2 hours
dl summarize benchmarks/experiments/default_llm_summarization.yaml   # about 20 minutes
dl probe --workspace <key> --commit "$(git rev-parse --short HEAD)"   # about 20 minutes
dl packets --generation <run> --summarization <run> --probe <run> --earlier <runs>
uv run python devtools/default_llm.py verdict ... --reading <file> --integration pending
```

Retrieval is deterministic: two earlier runs agreed to four decimals. Generated text and the
judge's verdicts vary a little from run to run, even at a fixed seed, so judged scores won't repeat
exactly.

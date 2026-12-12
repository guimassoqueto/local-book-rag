# Architectural decisions

What was decided while building this, and why. Most of these came from measuring something,
or from a failure that only appeared on real books or real model output. The spec of the first
version is `.TASK/task.md`; where one of these departs from it, it says so. Later changes have
their own specs, under `specs/` (see Process).

## Infrastructure

**Chroma's healthcheck uses bash, and its `IS_PERSISTENT` settings are gone.** Departs from the
spec's Compose file. The `chromadb/chroma` image runs the Rust server, with no Python, so the
original healthcheck could never pass and the app would never have started. The server also
ignores those settings: its `/config.yaml` already persists to `/data`.

**Ollama and ChromaDB are published on loopback only.** The spec's Compose file publishes them on
all interfaces, and its section 18 says not to expose them. Neither has authentication, and
Docker's published ports bypass host firewalls.

**The app container gets the GPU.** Not in the spec's Compose file, but the spec wants the
reranker able to run on it, and the image tested with GPU access.

**Nothing is kept in a volume.** Departs from the spec, which put ChromaDB and Ollama in named
volumes and mounted `data/` and `logs/` from the host. The owner wanted pruning the containers to
leave no data behind. So each container keeps its own data, `config/` is copied into the image, and
the repository no longer has `data/` or `logs/` folders. What it costs:

- `docker compose down` now deletes the library, the vectors and the models, as only `down -v` did
  before.
- A rebuild recreates the app container alone. Its library comes back empty while ChromaDB keeps
  the vectors, and the new catalog numbers its indexes from 1 again, so the first index would reuse
  the old `book_chunks_v1` collection with the old passages in it. Index versions are never reused
  within one catalog, but nothing carries the count across containers. `reset-everything` deletes
  every `book_chunks_v*` collection, so it is the first step after such a rebuild.
- A configuration change no longer reaches the app on a restart alone. It is copied into the
  running container with `docker compose cp`, since the rebuild that would bring it empties the
  library.

The Obsidian vault is the one exception, since constitution 3.3.0: a host folder the owner names,
holding the owner's notes and none of the library (see Obsidian vault).

**The app stops on SIGTERM, and Gradio's cache is swept.** The app is the container's first
process, and ignored the SIGTERM of `docker compose restart` until it was killed 10 s later, so
Gradio never shut down, and the files in its cache outlived the restart. `serve()` turns SIGTERM
into the interrupt Gradio closes on: a restart takes 1 s, and Gradio deletes its cache as it
closes. That cache holds a copy of every upload, such as a book added in the Library tab, up to
the upload limit. `delete_cache=(600, 3000)` also removes the copies older than 50 minutes every
10, so none waits for a restart. Gradio 6.32 sweeps uploads with the rest: `upload_file_set` is
one of the `temp_file_sets` that its sweep goes through.

**`make up` waits for a healthy stack.** It returned as soon as the containers had started, so
`make up && make pull-models`, the first run's commands, met a server still starting: both opened
the new catalog at once, and one failed (`.specify/bugs/catalog-first-start-race`, fixed in the
catalog). `--wait` returns once every service's health check passes, and fails if one doesn't,
which for the app is after its 60 s start period and ten checks 15 s apart.

**CUDA 13.4 torch.** The RTX 5060 Ti is a Blackwell GPU, which older CUDA builds can't drive.

## Dependencies

**Left out of the spec's list:** `FlagEmbedding`, because `CrossEncoder` loads both reranker
candidates and it would load the same model a second way; `aiosqlite` and `pytest-asyncio`,
because the service layer is synchronous (`pytest-asyncio` still arrives through LlamaIndex).

**Added:** `bm25s` and `PyStemmer` for lexical search, `py3langid` for language detection, which
is deterministic, and `tokenizers` for each model's own token counts.

**`langchain-community<0.4.2`.** ragas 0.4.3 imports a module that 0.4.2 removed.

**`ragas>=0.4.4`.** Listed unbounded, ragas went from 0.4.4 back to 0.3.1 in a `make update`:
`jiter` moved up to 0.19, `instructor` caps it below that, and 0.3.1 is the last ragas without
`instructor`, so the resolver gave up ragas rather than `jiter`. 0.3.1 has no
`InstructorBaseRagasLLM`, which `ProviderLLM` subclasses: `make test` stopped at collection, and
the generation benchmark couldn't judge. The bound is a constraint, like the one above, so the
dependency lists stay unpinned, and 0.4.4 is the version the judges were verified on. It holds
`jiter` below 0.19 for the whole project, `anthropic` and `openai` included, until `instructor`
lifts its cap: one lock resolves every extra together.

**`make update` and `make check-updates` name what went down.** uv lists a downgrade like an
upgrade, `Update ragas v0.4.4 -> v0.3.1` among fifteen others, and #27 kept it unread. An upgrade
lowers a package only when the resolver gives it up, so `devtools/lock_downgrades.py` reads uv's
lines and names each one after them, comparing versions as PEP 440 orders them.

**LangChain is only here through ragas**, in the `evaluation` extra.

## Configuration

**`.env.sample` is in `devtools/`,** matching the layout of this author's other projects, rather
than `.env.example` at the root.

**One place for each setting.** The spec has the reranker's `enabled`, `model` and `top_k` in two
files, and the context size in two more. Model identity stays in `models.yaml`, use in
`retrieval.yaml`, and `llm.context_size` is the active window, capped by
`generation.context.max_size`. Two copies of a setting would disagree sooner or later. The spec's
`Qwen3/Qwen3-Reranker-0.6B` is also a typo for `Qwen/`.

**Model-specific behavior lives in profiles**, keyed by model name. Switching models is one line,
and a model without a profile fails at startup instead of embedding without its instructions.

## Ingestion

**Books are Markdown, converted outside the application** (specs/005-markdown-only, v0.5.0).
Departs from the first version's spec, which read PDF, EPUB and Markdown. The owner converts every
book with Microsoft MarkItDown, with their own plugins and open-source ones, so converting inside
the application did the same work again, with readers they no longer used. PDF and EPUB also
carried most of the ingestion code: PyMuPDF and Docling's layout models and OCR, EbookLib, and the
cleaning of running heads and page breaks. A PDF or an EPUB is now refused with a message to convert
it first. Removing them took 45 packages out of the lock, Docling's dependencies and `torchvision`
among them, and the app image went from 10,997,762,162 to 10,372,670,123 bytes, 5.7% smaller.

**A book's title is its file's name, and it has no author.** The owner's conversions have no front
matter, and their top-level headings name no title, so they were already titled after their file
names. The name is what the owner controls when converting. The catalog keeps the author field, empty,
for a later feature that may read one. A single top-level heading is still the book's own title line
for the structure rules, so its text shows nowhere.

**Pages were dropped, not read from markers in the Markdown.** Only PDFs ever gave pages, and the
conversions have none. Citations, the passages shown and the prompt's passage header locate a
passage by book, chapter and section; the excerpt a summary's references quote is how to find it in
the text. Constitution VII was amended for it (2.0.1). The chunk metadata lost its two
page fields, so its schema version, which the index fingerprint holds, went to 2.

**The benchmark's books are pinned to their conversion.** They are the owner's Markdown conversions,
named by their sha256, with their originals and the conversion recorded: MarkItDown's version and
commit, each plugin's version and commit, Python's version, and the command. The questions hold only
for those files, so a newer conversion makes a new dataset version, validated again. The first
conversion showed the owner's PDF plugin writing code without fences, so that 22 of *Think Python*'s
46 top-level headings were Python comments and one split a chapter, and keeping running heads and
syllable hyphens. It was fixed in the plugin, since the application adds no rule for a conversion's
quirks. Then two of the 280 evidence quotes needed correcting, to `lexi-con` and `n − 1`.

**What isn't the book's text is left out, by Gutenberg's markers and whole headings**
(`.specify/bugs/publisher-back-matter`). E-books carry matter that isn't the book, and the
conversions keep it, so it was indexed as the book's:
- **The ads.** Asked about the advertisements at the end of *História econômica global*, `search`
  returned them first: its top four passages were the ads and the table of contents. They sat in a
  "Table of Contents" section at the end of its last chapter.
- **The rest.** Each Gutenberg book had a chapter of license (9 chunks), and *Think Python* had a
  chapter of table of contents (24) and one of printed index (28).

The pipeline now keeps only what lies between Project Gutenberg's own START and END markers, when a
book has both. It also drops a section whose whole heading names a table of contents or a printed
index ("Table of Contents", "Contents", "Sumário", "Index", "Índice remissivo"), down to the next
heading at its level or above. "Índice" alone isn't on the list, since Portuguese books use it for
either. Both rules run before the language is detected, so an English license no longer counts
toward a Portuguese novel's language. On the benchmark's dataset, retrieval gained nDCG@10
+0.005, an interval that barely leaves zero out, and no question got worse
(`docs/benchmark-results.md`).

The rules see only markers and whole headings. A publisher's pages without a heading, such as a
catalog record or a copyright notice, are the conversion's to remove, as the owner chose, so the
application guesses at no wording. This isn't a rule for a conversion's quirk: the matter is in the
e-books themselves. Dropping a chapter, as Gutenberg's header and *Think Python*'s contents were,
moves the chapters after it down by one.

**Normalization keeps the cleaning that applies to any text**: Unicode composition, ligatures,
invisible characters and whitespace. Its configuration section went with its only key.

**Chapter numbers are positions, not printed numbers.** A preface has no printed number and two
parts can both have a "Chapter 1", while a filter needs a unique key. The title keeps what is
printed.

**A heading that says "Chapter N" outranks its depth, when depth clearly got it wrong.** A table
of contents with a single entry left the 200 chapters of a novel as subsections. The rule only
fires when numbered headings far outnumber what depth found, because many books print "Chapter 3"
above a title that the table of contents already has.

**Tokens are counted with the embedding model's tokenizer**, since that is the model whose limit
matters. `cl100k_base` was 15% off on Portuguese.

## Indexing

**Queries embed on the CPU, indexing on the GPU.** Measured: 16 ms against 6 ms per query, and
5 against 59 chunks per second. This keeps the LLM alone in VRAM, as the spec asks.

**Each request names its device.** Left unset, Ollama keeps whatever runner is loaded, so indexing
after a chat silently ran on the CPU, 12 times slower.

**Input longer than the context is refused.** Ollama truncates it silently by default, which would
index part of a chunk as if it were whole.

**BM25 is built in memory for each search scope.** It takes 60 ms for a 1,300-chunk book, so there
is no second index on disk to keep in step with ChromaDB.

**Old Portuguese spellings match modern ones in lexical search.** The benchmark's *Quincas Borba*
prints Sophia, elle, anno and facto, where readers type Sofia, ele, ano and fato. 27 of the 46
question words that never matched the book were in it in an older spelling.
- **Only keys are folded.** Lexical search folds the keys it compares, never the text, so a
  question in either spelling finds the other. Nothing stored changes, so turning
  `bm25.historical_spelling` on or off needs no reindex, and it stays out of the index fingerprint,
  like the query template.
- **y → i comes before stemming.** Snowball's Portuguese stemmer doesn't take y for a vowel: it cuts
  "tipo" to `tip` and leaves "typo" whole.
- **The other ten patterns apply to the stemmed, accent-free key**, where they collide less. They are
  ph, th, doubled consonants, ct, gn, bd, a leading sc, a final z, an h between vowels and oup. z → s
  alone makes 72 groups of modern words identical when applied after stemming, and 124 before.
- **It needs stemming**, because the words kept apart (below) are stemmed keys.
- **It ships switched off.** On the benchmark, lexical search alone gained 0.030 Recall@5 on the
  novel, with an interval from −0.03 to +0.12. The default configuration didn't change at all:
  dense retrieval and the reranker already found those passages. One question gained its evidence,
  and one lost part of it: once folded, its "Sofia" matched the book's 347 Sophias, which crowded
  the evidence out. The spec had settled beforehand that a gain within noise ships the feature off
  (`specs/001-historical-spelling`).

**Modern words that a pattern would merge are left as they are.** The patterns were measured against
Debian's `wbrazilian` 3.0~beta4-25: 274,246 forms of modern Brazilian Portuguese, making 44,858 keys.
- **What the patterns would do**: they change 1,103 of those keys, and some would make different
  words identical, such as pacto and pato, facção and facão, or signo and sino.
- **Kept as they are**: the 97 keys involved keep their spelling, which is 34 for a final z, 20 for
  ct, 14 for gn, 12 for doubled consonants, 9 for y, 4 for th, 2 for bd, and one each for h and
  oup.
- **The result**: no two words of the list collide, and all 28 of the spec's pairs match. Dropping
  the colliding patterns instead would have left 5 of the 28.
- **The cost**: some of the 97 are variants of one word or name, which then stay apart, such as
  Souza and Sousa, Tereza and Teresa, or dactilógrafo and datilógrafo.
- **"Modern" means Brazilian.** In Portugal, facto ("fact") and fato ("suit") are two words, so
  European Portuguese readers get that false match.
- **Rerunning it**: `devtools/measure_historical_spelling.py` reruns the measurement after any change
  to a pattern, and fails while the kept keys in `app/retrieval/bm25.py` differ from what it finds.
  The word list, which is GPL-2, stays out of the repository.

## Generation

**Prompts are fitted before sending.** Ollama doesn't refuse a prompt that is too long. It cuts it
silently and answers from what is left: a 12,000-word prompt came back as 4,098 tokens read.

**Citations are normalized, and code is skipped.** `gpt-oss` cites as `【3】`, and `t = [1, 2, 3]` in
an answer parsed as citations of three sources, which looks right and is false.

**Summary citations are computed, not claimed.** Asked to carry source tags through map-reduce,
`gpt-oss` numbered them upward whatever they pointed at, and often dropped them. The model writes
no citations now: each statement is looked up in the chapter's chunks.

**A map step cut off by its limit is redone in halves.** Batches sized to the context left replies
cut off after 6 of 14 passages, and the end of each batch silently vanished, while the report said
51 of 51 chunks. Batches are now sized to what a reply can hold.

**Merges that don't condense ask for less.** Asked for 540 words, `gpt-oss` merged two partial
summaries into 1,200, hardly shorter than the two. A merge of three hit its limit, was split, and
the rounds stopped making progress: 2 of the benchmark's 6 chapters ended in "too long to combine".
Merge prompts now put the limit first, and leave room for the reply in the context. A merge that
comes back no shorter than its parts keeps the parts, and a round that doesn't take a tenth off
halves the length the next one asks for. Only rounds at the shortest length that still don't
condense end the summary. Without that halving, one of the two chapters still failed 2 times in
7. With it, both completed 7 times in 7, and a round asked for 270 words brought 2,500 tokens
down to 500.

**Reranking on CPU stays in `bfloat16`.** A library warning says it may be slow. Here it is three
times faster than `float32`, thanks to AVX-512.

**The answer's language is named, not described.** Told to write "in the language of the
question", `gpt-oss` answered 4 of the benchmark's 50 English questions in Spanish, and abstained
in English on 4 Portuguese ones. With the question's language identified and named, the same
questions on the same passages, at two seeds, gave 1 answer in the wrong language instead of 14,
and 3 wrong abstentions instead of 9. Repeating the general rule after the question made it far
worse: 32 of 90 answers came back in Spanish, French or German. Short questions are often too
ambiguous to identify ("Explain recursion." reads as French), so below a confidence of 0.5 the
general rule stays.

**Summaries name their language, and show their headings in it.** A book stores its language as a
code, and the summary prompts passed it on as one: told "Write in pt", `gpt-oss` and another local
model summarized both Portuguese chapters of the benchmark in English. Named, the language came out
right. The other model still copied the English headings it was asked to translate, even with the
language named, so the headings are listed already translated, for the six languages the interface
offers.

**What the application writes in a reply is in the reply's language too**
(`.specify/bugs/english-only-strings`). Two texts stood in for the model in English whatever the
language: the answer when the search leaves no passage to give a model, which isn't asked, and the
heading the references go under after a summary, which the application appends. Every *Quincas
Borba* summary of the ensemble's benchmark runs, Portuguese throughout, ended under "References".
Each now has a version for each of the six languages, picked as the model's is: the language
chosen, given by name in any case or by code, or else the question's, or the book's for a
summary. A language outside the six gets the English one, and a test fails when a language is
added to the configuration without its texts. The references come off a summary, for the judge,
the benchmark's rows and the ensemble's synthesizer, under any of the six headings, English
included, since saved summaries keep the one they were written with. Only the final block of
reference lines comes off: in the 456 answers and summaries stored from the benchmark runs, no
model wrote a references heading of its own, and one it did write would stay. The application's
words about a reply, such as a downloaded file's title and note or the commands' report lines,
stay in English, as the interface does.

**The Summarization tab downloads a summary, and the browser makes the file**
(`specs/011-summary-download`). The tab's button saved a summary into `data/summaries/`, which
lives in the app container: `make up` recreates it after any change to the code or to `config/`,
deleting what it holds, and the owner's machine can't open the file without copying it out
(Infrastructure). So the tab downloads the summary instead, as a Markdown file that stays on the
owner's machine. Keeping one in the library, for `reindex-all --regenerate-summaries`, is
`summarize --save`'s, as before. The service builds the file, its title, type line, summary and
note, and the tab only hands it to the browser. The browser makes the file from the page, instead
of a `gr.DownloadButton` serving it: that button downloads a file already in Gradio's cache at the
moment it is clicked, and the cache sweep (Infrastructure) deletes it after 50 minutes, so a
summary read for an hour would download nothing, without a word. Made in the page, the file can't
expire, and the click reaches no server. Once downloaded, the file has left the tab's report and a
saved summary's JSON file behind, so it ends with a note naming the model that wrote it, and that
one only: a summary is written by one model (Cloud models). An ensemble's names its synthesizer and
the members it drew on (Ensembles). The note is a closing line after a
rule, not Markdown's footnote syntax, which some viewers show as written and which needs a marker
in the text.

**The no-evidence marker is matched with any dash.** `gpt-oss` writes some hyphens as the
non-breaking hyphen, U+2011, and did so in the marker in 2 of 360 answers. Unrecognized, the
abstention was shown as an answer, with the marker in its first line. Another local model
translated the marker instead, as `[NO-EVIDÊNCIA]`, on the same question in both of its runs, with
the same result. A bracket that opens with `[NO-EVID` and closes within a word counts as the
marker now. The prompt still asks for it in English: changing the prompt would have changed what
the generation benchmark measured.

**The marker rule keeps its wording.** Some models sometimes abstain without the marker. This
happens when the passages mention what was asked about, but not what was asked: asked
who denounced the will, they reply that the text says only "someone", as if that were part of an
answer. Two rewordings were measured, and both made gpt-oss, the default, abstain on questions its
passages answer (`.specify/bugs/unmarked-abstentions/`):
- **The first** made three changes. It limited the partial-answer rule to questions that ask for
  several things, and asked for the marker "even when they mention the people, places or events
  it asks about". It also allowed adding what the passages do say after the marker. gpt-oss's
  wrong abstentions rose from 1 to 22 of 75, and its abstention quality fell by 0.233 (−0.322 to
  −0.144). About half said "the source doesn't contain the answer; however…", then gave it. Most
  of the rest denied an answer the passages hold. Another local model's unmarked abstentions, in
  60 questions asked in Spanish, French and German, fell from 8 to 3.
- **The second** kept only the narrower partial-answer rule. On the same contexts and seed,
  gpt-oss made 9 wrong abstentions, and the other model left 3 unanswerable questions unmarked
  instead of 1.

Tests on a single passage in six languages had favored the first wording, and predicted neither
result. A wording is better measured on the generation benchmark's own contexts, without the
judge, which takes minutes: whether a reply abstains needs no judging.

**Some models read their replies again for an abstention.** With `check_abstentions` in its
profile, a model that leaves out the marker is asked one more question, about its finished reply:
does it give the reader any of the information the question asks for? A NO makes the reply an
abstention. It is on for the Claude models (Cloud models). It was first proved on two local
models, removed since (the removal of v0.14.0, below).
- **After the reply, which displays the same way.** The application shows an abstention only once
  the reply is finished, under it. During streaming the marker is only removed.
- **The model that wrote the reply reads it.** Another model would often have to be loaded in its
  place, which costs far more than the check.
- **Without the passages.** The check reads what the reply gives, not whether the passages
  support it: weighing the evidence is what the rewordings moved, for every model at once.
- **Per profile.** The answering prompt doesn't change, so neither does any model's answer.
  gpt-oss, the default, runs no check: it left one abstention unmarked in 240 replies, and its
  check would reason on every answer.
- **Never at the cost of an answer.** A verdict it can't read, a failed call, or a check too long
  for the context leaves the reply an answer, and is logged.
- **Its tokens are logged with the reply's.** Its provider bills it, and the Claude models check
  every reply without the marker. The request's events (`question answered`, and an ensemble's
  member and synthesizer events) logged the reply's tokens alone, while the benchmark's rows
  counted both, until `.specify/bugs/reply-check-tokens`. The Chat tab's details still describe
  the reply's own inference, whose speed the check's tokens would distort.
- **The first wording asked for ANSWER or ABSTENTION**, and both local models took partial answers
  that say what is missing for abstentions, one 10 of 25 known answers, the other 2. Asking whether
  the reply gives any of what was asked, with "someone" for who counting as nothing, fixed that.
- **A phrase parser was ruled out.** Some answers are negations ("Mill does not state that he
  accepts…"), and some partial answers open by saying something is missing.

Its proof had each of the two local models read its own known replies, as in use: 23 and 20,
asked in six languages, all read as labeled but one. It also ran over the benchmark's replies:
- **Every unanswerable question left unmarked** was recognized.
- **Answers taken for abstentions**, in the two models' 150 and 75:
  - replies whose evidence retrieval had missed;
  - one that gives the amount asked, then concludes that the passages don't contain it;
  - a partial answer to `think_python_multi_section_05`, in both of one model's runs, depending
    on how the model was loaded.

Its limits, on the two local models it was first proved on:
- **A verdict on a partial answer depended on how the model was loaded.** "The book states… While
  the text does not provide a direct step-by-step parallel, it describes…" came out an answer
  under one load of the model and an abstention under another, every time within each, at
  temperature 0. The reader then sees the whole answer, under the note that the model found
  none. The owner kept the check on for that model: it ended its unmarked abstentions in Spanish,
  French and German, 8 of 60, and the proof marked this case as a known misread.
- **A model reads its own replies best.** Read by the other model, a few known replies came out
  otherwise: one took 4 of the other's terse partial answers for abstentions, and the other missed
  gpt-oss's "por alguém (o nome não é especificado)".
- **The benchmark's abstention quality didn't move**, 0.989 and 0.978. The unanswerable questions
  it now recognizes are offset by abstentions on answerable questions whose evidence retrieval
  missed, which the metric counts as wrong. `evidence_in_context` tells the two apart.

The proof went with those two models. `.specify/bugs/unmarked-abstentions` records it, and the tag
`v0.13.7` holds it.

## Cloud models

**Answers and summaries may come from a cloud model, picked per request.** Departs from the first
version's spec, which put local-first at the top of its design principles, and from the
constitution before 3.0.0, which kept all inference local. The owner wanted Claude beside the local
model for answers and chapter summaries (`specs/008-cloud-llm-providers`). Constitution 3.0.0 made
it an opt-in: the local model stays the default, and a cloud model answers only a request that
picks it, since a cloud call sends a book's text to a third party. That is the user's choice each
time, not a setting left on, and the request carries no more than it needs: the question and its
passages, or the chapter. One setting departs from it since constitution 3.2.0: `ENSEMBLE_DEFAULT`,
the owner's choice made once, opens the Chat and Summarization tabs on the ensemble, and nothing
else (Ensembles, "Tabs that open on the ensemble"). Embeddings, reranking, benchmarks and judges
stay local: a cloud model has no digest and no seed, so nothing that the index or a comparison
rests on can depend on one.

**Cloud models are allowed in the environment, with one profile per provider.** Two settings per
provider, `ANTHROPIC_API_KEY` and `ANTHROPIC_MODELS`, the fewest the owner could set, and read apart
from `Settings` and `EnvironmentSettings`, so that the key reaches nothing that records or copies
them, such as a benchmark's result. Allowing a model takes one name in `.env`, where an entry in
`config/` would take a rebuild. What a provider's models share is one profile,
`cloud_profiles.anthropic`, validated at startup with the rest of `config/`. Changing either
setting still recreates the app container, which empties the library: the README says so where it
explains them.

**The local model ends every sequence.** Whatever fails before it, a request gets an answer from
the model that runs here, unless that one fails too. A fallback list can't name it: it is always
last.

**A summary is written by one model.** When a step fails, the summary starts again from its first
step with the next model, instead of finishing with another: a summary whose parts came from one
model and whose final step from another would make its record false. The failed attempt's tokens
are recorded too, since they were billed. An ensemble's summary departs from this, in the open: its
members' summaries and its synthesis each come from one model, and its record names every one of
them (Ensembles).

**Only the sequence's models answer.** Anthropic's API can fall back to another model on its own,
which its reference advises turning on for Claude Opus 5.5 and Sonnet 5.5. It stays off: it would
answer a declined request with a model that the user didn't put in the sequence.

**`reindex-all` leaves a cloud summary as it was.** Writing the saved summaries again calls no
cloud model. A summary that names a cloud provider stays, whether or not that provider is
configured now, and is listed, with a caveat: its references were made from the chunks before the
rebuild, and summarizing the chapter again refreshes them. Writing it again with the local model
would replace a summary the owner paid for with another model's, behind their back.

**No temperature, and no seed.** The current Claude models refuse any sampling setting with a 400,
so `config/generation.yaml`'s temperature doesn't apply to them; its token limits do, with the
profile's room for reasoning added. The API has no seed, which is one more reason benchmarks don't
run cloud models.

**A silent model gets 120 seconds, once.** The SDK's own retries are off: they would try a timeout
again too, turning 120 seconds of silence into six minutes. The provider tries a request again
itself, at most twice, after a rate limit, an overload or a lost connection, waiting 2 then 6
seconds, or the API's `retry-after` when it is shorter than 10, and only before anything has
streamed. A timeout is never tried again, so the profile's `request_timeout_seconds` is the
longest a sequence waits on one model. The owner chose 120 seconds.

**Tokens are counted with an approximation, which runs low.** Claude's tokenizer isn't public, so
`o200k_base` stands in. On the real models it ran about a third low: Claude counted 3,801 tokens in
a question's prompt that the app estimated at 2,543, and 4,803 in a chapter summary's estimated at
3,143, 1.49 and 1.53 times as many, more than `generation.context.safety_margin` absorbs. Nothing
is lost to it: Principle V's rule exists because Ollama cuts a prompt silently, while the API
refuses one that doesn't fit, and the models' own window, a million tokens, is far above the
profile's. What changes is the cap: `context_size: 65536` limits a request to about 100K of
Claude's own tokens, not 64K. Counting exactly would cost a request for each passage fitted.

**The profile's values.** `reasoning: low`, since the tasks read passages and write a short answer
or a summary; `reasoning_tokens: 4000`, room for the reasoning beside task limits set for
`gpt-oss`; `context_size: 65536`, a cap on what one request sends, and so on its cost;
`request_timeout_seconds: 120`; and `check_abstentions`, planned off, since a check costs a call
per answer, and turned on by the first run on the real models (below). Each stays while the checks
on the real models pass: a case that a higher effort passes raises the effort, a reply that stops
at its limit without text raises the room for reasoning, and a reply that abstains in words turns
the abstention check on.

**Checked on Claude Haiku 5.5, Sonnet 5.5 and Opus 5.5 (2026-11-20).** `doctor` found the three,
each with a window of a million tokens, taking the profile's effort and adaptive reasoning. The
integration tests ran each on an excerpt written for them, five questions it answers, three it
doesn't, and a short summary, and the quickstart's checks ran on *On Liberty*. What they write
differently from the local model:
- **They cite as the app asks**, `[1]`, where `gpt-oss` writes `【3】`. Every citation resolved,
  none was invented, and each answer cited the passage that holds its answer.
- **Haiku abstains in words.** Sonnet and Opus opened all three unanswerable replies with the
  no-evidence marker. Haiku did once, and twice wrote the abstention without it: "The passages
  don't say how much the electric lamp and the diesel generator cost the harbor board", and "The
  passages do not give the name of the convoy's commander". So `check_abstentions` is on for the
  provider. Given those two replies, Haiku's own check read both as abstentions, and with the
  check on, the 9 unanswerable cases and the 15 answerable ones came out right on all three
  models. It costs one more short call per answer without the marker.
- **They write more.** Answers ran 750 to 1,000 tokens, reasoning included, against `gpt-oss`'s
  200 to 280 for the same question, with bold labels in Markdown ("**Society as a tyrant.**").
  Asked in Portuguese, Sonnet answered in Portuguese.
- **They are fast to start.** Haiku's first token came in 1.5 s, and its answers in 12 to 17 s in
  all, Sonnet's in 19 s; `gpt-oss` took 15 s once loaded. No request came near the 120-second
  timeout, and no reply stopped at its limit, so `reasoning: low` and `reasoning_tokens: 4000`
  held.
- **A summary fits in one step.** Haiku summarized a 7-chunk chapter in one step, reading 4,803
  tokens and generating 1,737, with 5 of 33 statements close to no passage. The longest chapter of
  *On Liberty*, 22,274 tokens by the app's count, fits the 52,177 that `context_size: 65536` leaves
  a one-step summary, so that value held too.

**A command marks the text it can't take back.** The Chat tab removes what a failed model wrote
before the next one starts. A terminal can't, so `ask` says on standard error that the text above
is discarded, and which model answers from the start. Holding a cloud answer back until it is
whole would leave nothing to withdraw, but would stream nothing either.

**The provider reads three things the plan's mapping left out.** The SDK reports an error that
arrives inside a stream, such as an overload after the request was accepted, with the stream's HTTP
status, 200, so the API's error type decides its reason: an overload or an API error is an outage, a
rate limit a rate limit, an authentication, permission or billing error a refused key, and any
other a rejected request. A reply that stops because it filled the model's window
(`model_context_window_exceeded`) is read like one that stopped at its token limit: an answer when
it has text. And a check that can't reach Anthropic, or gets nothing in time, ends with one row, as
a refused key does, instead of waiting the profile's 120 seconds once for each allowed model.

**Benchmark results from now on have another configuration hash.** `Settings` gained
`cloud_profiles`, which every result records with the rest of the configuration, so a run of the
same local setup has another `configuration_sha256` than one made before. Nothing in the code
compares the two.

**Anthropic's SDK is its 2.x line.** The plan expected 1.x; `uv add` resolved 2.12.0, which runs on
`httpx2` as planned, apart from the `httpx` that Ollama's client and LlamaIndex use, so neither
constrains the other. Its model descriptions come back as typed objects, which the provider check
reads for the effort and the adaptive reasoning that the profile sends.

**OpenAI came through the same structure.** `specs/009-openai-provider` added OpenAI's models as
`specs/008` meant a second provider to come: a provider kind of its own, registered in
`CLOUD_PROVIDERS` after Anthropic, its profile, `cloud_profiles.openai`, and its two settings,
`OPENAI_API_KEY` and `OPENAI_MODELS`. No service, tab or command changed: `git diff` lists none
of `app/services/`, `app/interface/` or `app/main.py`, and a unit test keeps any of them from naming
OpenAI. The structure needed four changes, each for every provider:
- **Each kind names the efforts its profile may hold.** `CloudProfile.reasoning` listed
  Anthropic's names only, and OpenAI has two more, `none` and `minimal`. The profile now takes
  every provider's names, and the kind says which are its own: a profile with another one stops
  the app at startup. Anthropic's may still be empty, sending no effort; OpenAI's must name one,
  or each model would reason at its own default.
- **A name that two providers offer stops the app.** The choices kept the first provider's model
  for a name, so a name in both lists would have gone to Anthropic without a word. The same rule
  refuses a cloud name that is also the local model's, in either list.
- **"Out of credit" is a reason of its own** (below).
- **The retry waits moved to one place.** Both providers try a rate limit, an overload or a lost
  connection again after 2 and 6 seconds, or a shorter `retry-after`, from `app/generation/cloud.py`;
  Claude's provider tests pass unchanged on it, and so did Claude's integration tests.

**OpenAI's Responses API, streamed, and read raw.** Only the Responses API returns a summary of a
model's reasoning, which the Research tab shows, and OpenAI steers its reasoning models to it. The
provider reads the raw event stream rather than the SDK's `responses.stream()` helper, whose
final response exists only after `response.completed`, while a reply cut off by its limit ends
with `response.incomplete`, an answer when it has text. A request carries the prompt's messages
with their own roles and text, `system` included, so that the prompt is the local model's byte for
byte; the token limit, with the reasoning room added; the effort, and a request for the
reasoning's summary; `store: false`, so that OpenAI keeps no response for later retrieval; and
`truncation: "disabled"`, so that a prompt too long fails instead of losing its first messages,
the instructions among them, as Ollama would cut it. It carries no tool, so a reply can come from
the passages only, no sampling setting, which the GPT-6 models refuse, and nothing that names the
user or the library. The client is given the key and OpenAI's address, so `OPENAI_BASE_URL` can't
send either elsewhere; the benchmarks' judges, which reach Ollama through OpenAI's library too,
are given Ollama's address and a key of their own, and a unit test checks that every client of the
library in the app is.

**An account that can't pay is said as such, and not tried again.** OpenAI answers an exhausted
account with the status of a rate limit, 429, so the error's code decides: `insufficient_quota`,
`credit_balance_exhausted`, and the spending and usage limits of the organization or the project
are "out of credit or over a spending or usage limit", never tried again, since waiting doesn't
fix them. Only a 401 is a refused key: a 403, for a model the project may not use or a country
OpenAI doesn't serve, is a rejection with OpenAI's code. OpenAI's error messages are never shown,
since a refused key's message quotes the end of the key. Anthropic's billing error still reads as a
refused key, since Claude's provider was left as it was; moving it to "out of credit" is a
follow-up.

**What OpenAI doesn't document is handled, and was never needed.** OpenAI streams some models only
to a verified organization, without saying which error it gives: the provider recognizes it by
the parameter it names, `stream`, or by its words, says "OpenAI streams this model only to a
verified organization", and never asks again without streaming, which would leave the request
without the bound on a silent model (the owner's choice). The owner's organization streamed all
three models. Likewise, a request refused for asking a reasoning summary is sent once more without
it; OpenAI accepted the request on all three.

**Checked on GPT-6 Luna, GPT-6.1 Terra and GPT-6.2 Sol (2026-11-20).** The integration tests ran
each on the excerpt that Claude's models pass, five questions it answers, three it doesn't, and a
short summary: all 30 cases passed, beside Claude's three models' 30, in 145 s. A probe asked each
one answerable and one unanswerable question more. What they write differently:
- **They cite as the app asks**, `[2]`, and every citation resolved to the passage that answers.
- **They abstain with the marker, every time,** and then cite the passage that shows what is
  missing: "[NO-EVIDENCE] The passages say Marta inherited the lighthouse-keeper post from her
  father, but they do not give his name. [1]". So `check_abstentions` stays off for OpenAI.
- **They write little, and don't reason.** At effort `low`, OpenAI reported no reasoning tokens
  for these questions, so no summary of the reasoning came back, and the Research tab says that
  none did. Answers ran 31 to 57 tokens, where Claude Haiku's ran 99 to 280 and Sonnet's 82 to 186
  on the same questions; a one-step summary generated 294 to 398.
- **They start fast**: the first token in 0.7 to 1.0 s, a whole answer in 1.0 to 1.6 s.
- **They report the name they were asked for**, with no dated snapshot.

**The token estimate is close for OpenAI.** `o200k_base`, the encoding tiktoken gives the GPT-5
and GPT-4o models, has no entry for GPT-6 yet. On the real models, OpenAI counted 1.015 to 1.018
times the app's estimate, about 10 tokens a prompt, which is the messages' formatting: well within
`generation.context.safety_margin`, so `context_size: 65536` caps about 64K of OpenAI's own
tokens, where Claude's caps about 100K of Claude's.

**OpenAI's profile's values.** `reasoning: low`, which all three take, which OpenAI advises over
`none` or `minimal`, and which passed every case; `reasoning_tokens: 4000`, which no reply came
near; `context_size: 65536`, as for Claude, a cap on one request's size and cost, at most about
$0.13 on `gpt-6.2-sol`; `check_abstentions: false`, since every unanswerable case got the marker;
and `request_timeout_seconds: 120`, the owner's bound for Claude, with silence meaning that nothing
at all arrives, not even an event of the stream. No model was dropped from the owner's list.

**OpenAI's SDK came as RAGAS's dependency.** `openai` 3.3.0 was already in `uv.lock` for RAGAS, and
became a direct dependency without moving. The unit tests' fakes are built from its own types, so
a release that changes what the provider reads fails `make test` when `make update` brings it.
`Settings` changed again, with `cloud_profiles.openai` and the efforts' names, so a benchmark run
records another `configuration_sha256` than one made before.

**Gemini came through the same structure, and needed nothing of it.** `specs/012-gemini-provider`
added Google's Gemini models as 009 added OpenAI's: a provider kind of its own, registered in
`CLOUD_PROVIDERS` after OpenAI, labelled "Google", its profile, `cloud_profiles.gemini`, and its
two settings, `GEMINI_API_KEY` and `GEMINI_MODELS`. Unlike OpenAI, it changed no shared module:
`CloudProfile.reasoning` already took every one of Google's thinking levels, among OpenAI's names;
the startup rules, the failure reasons and the retry waits served a third kind as written. `git
diff` lists none of `app/services/`, `app/interface/`, `app/main.py`, `app/config/`,
`app/generation/base.py`, `cloud.py` or `factory.py`, and a unit test keeps the services, the tabs
and the commands from naming Google or Gemini. One guard test changed: `test_container.py` took
`gemini` as its example of a provider the app doesn't implement, and takes `mistral` now.

**Google's Interactions API, streamed, with three of its defaults turned off.** Not the Gemini
API's OpenAI-compatible endpoint, through OpenAI's provider at another address: it would hide
Google's error codes, its thinking level and its thought summary behind OpenAI's shapes, as
Ollama's endpoint hid `num_ctx`. Google calls the Interactions API its new interface and
`generateContent` legacy, and only the newer API's errors
say what the app tells apart by a code of their own: `authentication` (401) for a bad key, where
`generateContent` answers one with a 400; `payment_required` (402) for a prepaid balance used up;
`quota_exceeded` against `rate_limit_exceeded`, which share the status 429; and the generation
blocked codes, `recitation` among them. Its client's timeout is httpx's, between bytes, where
`generateContent`'s also sends Google a deadline on the whole request, which would cut a long
summary after 120 seconds of generation rather than of silence. It had three defaults to undo,
each held by a unit test:
- **It stores each interaction**, for 55 days on a project with billing and a day on the free
  tier, so that a later one can continue it: every request sends `store: false`.
- **Its client retries on its own**, up to four times within 30 seconds, where the SDK's
  `generateContent` path doesn't: the client is built with one attempt, so the provider's rules
  are the only retries, a timeout never tried again.
- **It continues an unfinished reply on its own**, sending another request that bills the input
  again: `automatic_continuation=False`, and a reply left unfinished fails, said with its status.

A request carries the prompt's system messages as its `system_instruction`, joined as Claude's
are, and its other messages as `user_input` and `model_output` steps; the token limit with the
thinking room added; the profile's thinking level and a request for its summary; and nothing else:
no tool, no sampling or safety setting, no label, no service tier. Google's defaults for the
safety categories a request can set are off for Gemini 2.5 and later. The thought signatures that
come back, an encrypted record of the reasoning for later turns, are dropped.

**The client takes nothing from the environment.** Google's library reads more of it than
OpenAI's: the key from `GOOGLE_API_KEY` before `GEMINI_API_KEY`; Vertex AI from
`GOOGLE_GENAI_USE_VERTEXAI` or `GOOGLE_GENAI_USE_ENTERPRISE`; another address from
`GOOGLE_GEMINI_BASE_URL`; another API version from `GOOGLE_GENAI_API_VERSION`; and, from
`GOOGLE_GENAI_CLIENT_MODE`, a record mode that writes requests and replies to files. The client is
given `vertexai=False`, the key, Google's address, `v1beta`, one attempt and a `DebugConfig` with no
mode, so none of them can change it, and a unit test builds the SDK's real client with all of them
set. The key goes in the `x-goog-api-key` header, never in an address. Three libraries the app
ships read Google's variables on their own: ChromaDB's Google embedding function, `GEMINI_API_KEY`,
which never runs, since every collection is created and opened with `embedding_function=None`, as
a unit test holds; and `instructor`, through RAGAS, and LangChain's community package,
`GOOGLE_API_KEY`, in branches the app never builds, the judges keeping their client to Ollama. Only
`GEMINI_API_KEY` and `GEMINI_MODELS` reach the container. The list is what this found, on
2026-11-28, and is to be searched again after `make update`:

```bash
grep -rlE "GEMINI_API_KEY|GOOGLE_API_KEY" .venv/lib/python3.13/site-packages --include=*.py \
  | sed 's|.venv/lib/python3.13/site-packages/||' | cut -d/ -f1 | sort -u
```

It lists `chromadb`, `google` (Google's own SDK), `instructor`, `langchain_community` and `ragas`,
whose hit is a string in its command line's help.

**Google's errors are told by their code, a 403 as OpenAI's.** Only an authentication error, or a
400 whose reason is `API_KEY_INVALID`, is a refused key, said the same either way. The Interactions
API answers in two forms. Its own, which its error page documents, names a code,
`{"error": {"code": "payment_required"}}`, as the empty prepaid balance came back. But a bad key
came back, on 2026-11-30, not as the documented 401 `authentication`, but as a 400 in Google's
older form, the one the Models API uses: a list holding `{"error": {"code": 400, "status":
"INVALID_ARGUMENT", "details": [{"reason": "API_KEY_INVALID"}]}}`. The provider's first version
read only the documented form, and would have said a bad key's question was "rejected: 400"; the
stack check with a wrong key found it, before any user did. The provider now reads both forms: the
older one's status, lowercased, stands for the code, and its reasons are read too. A 403,
`permission_denied`, is a rejection with its code, as OpenAI's is:
Google gives it for a key restricted to other APIs, one blocked as leaked, the API not enabled, or
a project that needs verification or billing changes, and doesn't say that none is a model's, so
`doctor` fails each model's row with it and goes on. `payment_required` and `quota_exceeded` are
out of credit, never tried again; any other 429, Google's spend limit included when its code
doesn't name it, is a rate limit, which costs two short waits. A `recitation` is a decline, said
"it declined the request (its reply repeated its source too closely)", wherever Google reports it:
as an error event, or as a step's error. Google's messages are never shown or logged; the SDK's
errors, whose text holds the whole response body, are never formatted.

**A review found four ways a failure was read too narrowly, none of them met yet.** Each is
handled now, with a unit test:
- **A failed interaction may carry its error on a step only**, on the completed interaction, which
  had been read as "rejected: failed": a recitation said as a rejection, an outage not tried again.
- **A step's error may name only a gRPC number**: 13 and 14, `internal` and `unavailable`, are
  outages, tried again as an HTTP 503 is; 8 a rate limit; 16 a refused key.
- **A stream may close after a status update that ended the interaction**, `failed`, `cancelled`,
  `budget_exceeded` or `requires_continuation`, without `interaction.completed`. It had been read as
  a lost connection, and the same paid request sent twice more; it is never sent again now. The
  SDK has no type for an `interaction.cancelled` event, which it hands over as `UNKNOWN` with its
  raw type: the provider reads that type, and ends the request.
- **Google's older names without an HTTP status**, in an error event or a step's reason:
  `resource_exhausted` is a rate limit, `unauthenticated` and `API_KEY_INVALID` a refused key.

The check also catches a reply that isn't Google's JSON, such as a proxy's or a captive portal's
page, which the SDK raises as a `ValueError` that would have crashed `doctor`: it is Google out of
reach, one row. OpenAI's check needs no such guard, since its SDK raises its own error for a reply
that isn't JSON. And `httpx2`, which the provider imports for its error classes, is a direct
dependency now, where it came only through Google's and Anthropic's SDKs.

**The generated tokens count the thinking once.** Google doesn't document whether
`total_output_tokens` already holds `total_thought_tokens`, so the provider counts
`total_tokens − total_input_tokens − total_tool_use_tokens` when Google reports the total, which
holds each once either way, and adds the two otherwise. On the real model, the output left the
thinking out: a reply reported 745 tokens read, 32 of output and 81 of thinking, for a total of 858,
and the provider counted 113 generated.

**Checked on Gemini 4 Neon alone (2026-11-30).** The spec's clarification allowed the four Gemini 4
models; after the first run, the owner chose `GEMINI_MODELS=gemini-4-neon` alone. The integration
tests ran it on the excerpt that Claude's and OpenAI's models pass, five questions it answers, three
it doesn't, and a short summary: all 9 cases passed, beside the key check and the probe of what
Google doesn't document. What it writes, and what Google reported:
- **It cites as the app asks**, every citation resolving to the passage that answers.
- **It abstains with the marker, every time**, on the three unanswerable questions, so
  `check_abstentions` stays off for Google.
- **It thinks, and says little of it.** At level `low`, its replies generated 237 to 646 tokens,
  the thinking included, against OpenAI's 31 to 67 on the same questions; a one-word probe brought
  no summary of its thinking back. The summary generated 1,671. No reply stopped at its limit, so
  `reasoning_tokens: 4000` held.
- **It reports the name it was asked for**, `gemini-4-neon`, and its replies end `completed`; no
  reply came back `incomplete`, so how Google marks a reply cut by its limit is still unseen.
- **No recitation**, on the excerpt, which was written for the tests, nor on the library's book,
  *A Era das Revoluções*, a translation under copyright, where Neon answered three questions about
  the book's own subject, in Portuguese, and summarized its "Capítulo 2: A revolução industrial",
  62 chunks, the app's chapter 9 (the app's chapter 2 is the title page). Four requests show that
  recitation isn't common on this book, not how rare it is. The summary took one step, read 20,764
  tokens, generated 3,415, and cited 21 statements, none without a source, in 38.6 s.
- **It is slow, and varies.** On the stack, its answers took 18 to 32 s in all, once 83 s for a
  question that took 20 s before; none came near the 120 s of silence that ends a request. The
  eleven integration cases took 11 minutes.
- **Its description** says it thinks, takes 1,048,576 input tokens and 65,536 output tokens, and
  lists `generateContent`, `countTokens` and `batchGenerateContent`, so `doctor`'s rule that a text
  model lists `generateContent` holds.
- **An empty prepaid balance** came back, before the owner added credit, as a 402 with the code
  `payment_required` on every request, the key check passing: said as out of credit, tried once.
- **Still unseen**, since no request met them: where Google sends a recitation (an error event or a
  step's error, both read), how it marks a reply cut by its limit (read as `incomplete`), and
  whether a 403 can be one model's (read as a rejection, each model's row failing alone). The
  provider handles each as research.md R3 and R4 planned; a request that meets one is to be
  recorded here.

**The token estimate runs low for Google.** On the eight question prompts and the summary's,
Google counted 1.133 to 1.146 times the app's `o200k_base` estimate, more than the 1.11 that
`generation.context.safety_margin` absorbs. Nothing is lost to it, since the API refuses a prompt
that doesn't fit: `context_size: 65536` caps about 75K of Google's own tokens, where OpenAI's caps
about 64K and Claude's about 100K.

**Google's profile's values.** `reasoning: low`, which every Gemini 4 model takes, and which passed
every case; `reasoning_tokens: 4000`, which no reply came near; `context_size: 65536`, as for the
other providers; `check_abstentions: false`, since every unanswerable case got the marker; and
`request_timeout_seconds: 120`, the owner's bound for the others, silence meaning that nothing at
all arrives, not even an event of the stream.

**Google's SDK brought `tenacity` down.** `google-genai` 3.6.1 requires `tenacity` below 9.2, so
`uv add` moved it from 9.2.1 to 9.1.4. The app's own use, the embedding provider's retries, takes
nothing newer, and every test passed on it. It also brought `google-auth`, unused with an API key,
and reuses the `httpx2` that Anthropic's SDK already pulled. The unit tests' fakes are built from
the SDK's own event, interaction, model and error types, so a release that changes what the
provider reads fails `make test` when `make update` brings it. `Settings` changed again, with
`cloud_profiles.gemini`, so a benchmark run records another `configuration_sha256` than one made
before.

## Ensembles

`specs/013-llm-ensemble`: a panel of two or more models answers a question, or summarizes a chapter,
each on its own, and a synthesizer outside the panel writes the final answer or summary from theirs.
Opt-in twice: `ENSEMBLE_ENABLED` offers it, and each request picks it. Since
`specs/015-ensemble-default`, the owner can make the second opt-in once, for the tabs alone, with
`ENSEMBLE_DEFAULT` (below).

**A panel and a synthesizer, in one round.** The owner asked for several models' answers and one
that writes the final synthesis. Debate, where the members read each other's answers and answer
again, multiplies every request by its rounds and lets a confident member pull the others its way;
a judge that picks the best answer throws away what the others got right. One round, and a
synthesis that keeps what the passages support from every answer, costs one request more than the
panel, and leaves the members' answers as they wrote them, for the reader to compare.

**The synthesizer reads the passages, and sits outside the panel.** It gets the same numbered
passages as the members, so that it can check each claim against the passage cited, and leave out
what no passage supports, however many answers say it: the answering prompt's rules, in its words,
plus the drafts'. A model that judges text favors its own ("LLM Evaluators Recognize and Favor
Their Own Generations", 2024), so the synthesizer is never a member. It also favors the answer it
reads first ("Judging LLM-as-a-Judge with MT-Bench and Chatbot Arena", 2023): the answers reach it
under letters, in an order drawn for each request, without their models' names, and the order is
recorded. Their lengths can't be hidden. A member's
reasoning is never sent: it isn't part of its answer, and would multiply what is sent.

**No score is shown.** Nothing scores, ranks or votes on the members' answers: a score from a model
is a model's output, which the judges' story in Evaluation says not to trust unproven, and a rank
would read as a verdict on the providers. Each member's answer is shown in its own accordion,
closed under the final answer, for the reader to open.

**Every member abstaining skips the synthesizer.** When every member that answered found nothing in
the passages, a synthesis could only abstain too, or answer from what the members refused to claim.
The answer is an abstention, with a fixed sentence, and the synthesizer isn't billed. The sentence
is written in the language the members were asked to answer in, as the summaries' headings are
(Generation): in English alone, it answered in English the five Portuguese questions of the
benchmark on which both members abstained in Portuguese.

**Failures.** A member that fails leaves the synthesis to the others: even one answer goes to the
synthesizer, which still checks it against the passages. Every member failing leaves the request
to the local model alone, through the single model's path, as a sequence's last model; when the
local model was a member, the request ends with every failure listed, since asking it again would
repeat what failed. A synthesizer that fails, or whose prompt doesn't fit its window, ends the
request without a final answer, the members' answers standing: they are what the providers were
paid for. A prompt is never cut to fit: Ollama would cut it without a word, and a cloud model would
bill it.

**One search, one list of passages.** The passages are fitted once, for every member and the
synthesizer together, the synthesizer's budget setting aside every member's answer at its token
limit, so that `[3]` means one passage everywhere. Fitting each model to its own window would let a
number point at a passage another model never saw. The cost: a local model in the panel, or as
the synthesizer, narrows every member's passages to its 8K window.

**A summary from a synthesizer and several members.** It departs from `specs/008` FR-019, "a
summary is written by one model", which keeps a summary's record true. An ensemble's record stays
true another way: each member's summary is one model's whole summary, through `write()`, and the
synthesis is one final step by the synthesizer, whose statements are cited by lookup as any
summary's are. Its JSON file keeps today's keys, from the synthesis, and gains `ensemble`, naming
the synthesizer, whether it read the chapter, and each member with its letter, outcome, steps and
tokens. The members' summaries go to the synthesizer as their models wrote them, without lookup's
citations and references, which quote the book; the chapter's text goes in when it fits beside them,
and it is what's left out first. `reindex-all --regenerate-summaries` keeps a synthesis whichever
model the synthesizer was: keeping only cloud providers' summaries would rewrite, with the local
model alone, a synthesis by the local model of cloud members' summaries.

**The single model's path doesn't move.** The ensemble runs the question-answering and
summarization services' own steps, made public with no change in behavior (`fit_passages`,
`reply_stream`, `stream_from`, `chapter`, `write`, `write_from`, `summarize_with`, `cite`, `kept`),
and the existing tests of both services pass unchanged. A member is read exactly as a single model:
the same prompt, filters, reader and reply check, the check going to the member's own provider.

**The members run in threads, and share their provider's client.** Every provider is synchronous,
so the members run in daemon threads, joined by a queue that the request's generator alone reads:
an executor's threads are joined at exit, which would make an interrupted command wait for every
member. A closed page stops only the generator, so a synthesizer not yet asked never is, while the
members already asked run to their end and log their outcome, since they are billed. None of the
SDKs says whether a client may be shared across threads, and each builds on `httpx2`, whose
connection pool locks its own state, so members of one provider share its client. The integration
case that runs two models of one provider as members at once was skipped on 2026-12-06: each
provider's allow-list in `.env` held one model. Until it runs, a failure there would fall back to
a client for each member, which changes how every provider is built.

**The synthesis on the real models.** Before the stack, the integration tests ran each allowed
cloud model, `claude-opus-5-5`, `gpt-6.2-sol` and `gemini-4-neon`, and `gpt-oss:20b`, as the
synthesizer, on answers and summaries written for the test
(`tests/integration/ensemble_cases.yaml`):
- **Answers.** All four synthesized every case: two answers that agree, cited; an answer with a name
  the passages lack, the name left out; an abstention beside a supported answer, answered; a
  question in Portuguese, answered in Portuguese. No synthesis mentioned the drafts, every citation
  resolved, and none stopped at its token limit: Opus wrote 102 to 185 tokens, reasoning included,
  Neon 128 to 363, Sol 30 to 53, `gpt-oss` 59 to 141.
- **Summaries.** All four kept the brief type's seven sections and wrote no citation of their own;
  given two summaries that disagree on a year, without the chapter, each gave neither year. Neon
  generated 2,226 tokens for a brief synthesis, most of them thinking, within the type's limit and
  the profile's room for reasoning.
- **End to end**, through the owner's panel, Opus and Sol answering and Neon synthesizing, a
  question and a summary of the excerpt were synthesized as expected.
- **The token estimate** of a synthesis prompt runs as for a single prompt: Claude counted 1.53 to
  1.63 times the app's `o200k_base` estimate, Gemini 1.12 to 1.18, OpenAI 1.01 to 1.03, and
  `gpt-oss`, through its own tokenizer, 1.09 to 1.19.
- **No prompt changed** after these runs: `contracts/prompts.md`'s first wording passed every case.

**The plan's own choices.** The settings are read like a provider's, apart from `Settings`, so
neither a benchmark's configuration hash nor `config/` changes. Every rule of a choice, a
combination of options included, is the service's (`PanelChoices.choose()`): the commands' parsers
only parse, and the tabs only read their controls. The notice is built in the service, and follows
every change in a tab, so a request goes only to the models it named. The Chat tab builds one
place for each model offered, which a request fills in its panel's order, since Gradio needs its
components when the page is built; with the flag off, nothing of the ensemble is built, and the page and its
API are as before. A member's log event names its letter, known only once every member has ended:
a request abandoned before then writes its members' events without one, from whichever thread ends
last.

**Each member in an accordion, named for its model, with its own download.** Each member's answer
first streamed into a Markdown box labelled with its model, and the members' summaries sat in one
accordion, "The panel's summaries". The owner's check of the tabs found that no model was named:
Gradio 6's Markdown draws no label, its frontend never reading `show_label`, and the unit tests,
which read the label from the component, passed. So each member's answer or summary is in an
accordion of its own, whose title Gradio does draw: the model, its provider and how it ended,
`claude-opus-5-5 · Anthropic: answered in 23.4 s`. Closed is the default the owner asked for, so
that the final answer, the one open, is what the tab shows first; the titles say, closed, which
member is still writing, answered, found nothing or failed. An update names only what it changes,
and Gradio sends only the arguments an update was given, so a member's end retitles its accordion
without closing one the reader opened. Each member's answer or summary downloads on its own, beside
the final one's, which stays the main button, as the owner asked: its file's name ends with the
model's, so it can't overwrite the final one's, and its note says that the model wrote it as a
member of the panel. When the synthesizer fails, the members' summaries are still offered: FR-025
withheld only a summary that would pass for the final one, and a member's file says whose it is.
The Chat tab had no download, so it gains one for the final answer. It is built only with the
ensemble on, so that the tab is as before with the flag off. With the ensemble on, it also offers
a single model's answer, since a button disabled after an answer would look broken. A file is
offered only for an answer a model wrote: the fixed sentence of every member abstaining isn't one.
Every file is made from the answer or the summary alone, by the service, and in the browser, as a
summary's always was (Generation).

**What the review against the spec changed.** `/speckit-converge`, run once the owner had checked
the tabs, read the code against the spec and found what the unit tests had been written to:
- **A member's summary is "stopped at its token limit" only when a step that wrote it was.** The
  label counted every incomplete step, the claim check's included, which writes none of the
  summary: the synthesizer would have been told to distrust a complete summary.
- **A failed synthesis's tokens are reported and logged when they are known.** A summary's
  finished steps were billed, so the report and the log carry them. An answer's synthesis that
  broke before its end reports no tokens, so it records none. One that came back to its end without
  text was billed too, and records its tokens since the fourth review (below).
- **The tabs offer the synthesizers the service lists for a panel.** They used to work out
  themselves that a member can't be the synthesizer: a second copy of a rule (Principle IV).
- **Every startup refusal of a model's name lists the models offered,** a synthesizer setting
  that names two models included: it used to stop before the models were known, without naming
  either name. An `ENSEMBLE_ENABLED` that is neither true nor false names no model, so its refusal
  says only that it takes either.

**What the second review changed.** A second `/speckit-converge` found what the first had left:
- **The Summarization tab's ensemble handler is a generator.** A summary whose page closed while
  its members wrote still asked the synthesizer, and billed it. Measured on Gradio 6.32 with a
  throwaway app and no model, a plain handler runs to its end after its page closes, and a
  generator stops at its next yield. So the summary service yields its members' progress, and one
  last line before the synthesizer is asked, and the tab yields at each. `summarize()` keeps its
  shape for the command, which an interrupt stops at once.
- **The tabs show only what the service says.** The Chat tab counted for itself the answers the
  synthesizer got, and the rebuild's notice searched its report's lines for "(synthesized by "; the
  service now says both (Principle IV). The members' accordions show once the service says they
  are asked, so a search that found nothing never shows them writing, even for a moment.
- **The logs name who spent what.** When the local model answers alone, the request's event logged
  its tokens under the synthesizer's name: they are in the local model's own event, and the
  request's are null. The local model's failure after the panel's was never logged, since it was
  asked alone, with no earlier attempt in its sequence: it is, as a sequence's last failure is.
- **No letters for a synthesis never sent.** A prompt too long for the synthesizer sends nothing,
  so no member stands for a letter, in the answer, the summary or the log.
- **A failed member's time is shown**, how long it was waited on, in its accordion, its Research
  tab row and `ask`'s line.

**What the third review changed.** A third `/speckit-converge` found no requirement missing, only
failure paths that said less, or other, than what happened:
- **A synthesis never sent has a reason of its own.** A prompt too long for the synthesizer read
  "it rejected the request: the answers don't fit its context", as though its provider had seen
  it. It fails as `too long` now, "…, so nothing was sent", a reason no provider raises. A single
  model's sequence keeps its words, which `specs/008` set.
- **A failed summary synthesis says whether the chapter went.** The notice can only say the
  chapter's text may go, since it goes when it fits beside the summaries; the report said so
  after a synthesis, but not after a failed one, whose provider may have had it. It does now.
- **Every event of a request has one ID, and the synthesizer's attempt is logged on every path.**
  The local model working alone logged under an ID of its own, and a failed synthesizer's reason
  was nowhere in the logs. An answer whose page closed once the synthesizer was asked logged no
  request at all, though that request was billed: `ensemble synthesis abandoned` says so. Measured
  on Gradio 6.32 with a throwaway app, a closed page's generator is closed at once, its `finally`
  run, so a closed Summarization page still logs its members.
- **The benchmark keeps the tokens of a reply that came back without text**, as the app does. No
  recorded run had a failed row, so no figure changes.
- **The Chat tab says the rest**: each failed member in every final status, an abstaining member's
  invented numbers, which `ask` printed, and in the Research tab that no model was asked when
  nothing was retrieved. The all-abstained sentence takes a language given to `ask` in any case, or
  by its code, as the members were told to write in it.

**What the fourth review changed.** A fourth `/speckit-converge` found less again, on rare failure
paths and in the records:
- **A reply that came back without text records its tokens.** A member or a synthesizer that
  spent its whole limit on reasoning, the likeliest failure of a reasoning model writing the final
  answer, was billed for that reply, but its attempt and its log events held nulls.
  `GenerationError` now carries the reply's stats, and an ensemble's attempt and events keep its
  tokens. A single model's attempt keeps none, as before. A summary already counted its failing
  step's.
- **The members' letters reach the log only once the synthesizer is asked.** They were written a
  step earlier, so a page closed at the status that names the synthesizer logged letters for
  answers or summaries that were never sent.
- **Every member's event is written, whatever ends the request.** An unexpected error after the
  panel and before the synthesis prompt, such as a tokenizer's, left them all unwritten, though
  each member was billed.
- **The Research tab shows the members' prompt only after an ensemble's answer.** With the
  ensemble on, the accordion showed, empty, after a single model's answer.
- **The records say what the code does.** The refusal of a panel without the ensemble lists no
  model, and a closed page stops the synthesizer only when it hadn't been asked yet.

**What the fifth review changed.** A fifth `/speckit-converge` found four gaps, all on failure
paths or in the records:
- **The views show what a reply without text spent.** The fourth review kept those tokens, but only
  the logs had them. A failed member's box in the Chat tab, its Research tab row and `ask`'s line
  give them now, as an answering member's do. The synthesizer's failure and each failed member's
  line in the last status give them too, as a summary's failed attempt does. Unlike a summary's,
  which counts only a cloud model's, they show for a local model too, since an answer's box gives
  every model's tokens.
- **The benchmark counts what a failure spent.** A variant's failed summary had null tokens, its
  error not saying what its finished steps spent. It is now written through
  `ChapterSummarizer.write()` with a run of its own, which counts them, as a failed reply that came
  back without text keeps its own. No recorded run had a failed row, so no figure changes.
- **A member broken by a bug is logged.** The fourth review wrote every member's event when an
  unexpected error ended the request after the panel. One raised inside a member's own task left
  that member's event unwritten, though its request was sent. It is written now, `failed`, its
  reason `unexpected error`, which no `FailureReason` names, never the error's text.
- **The records say what the code does**: `ModelChoiceError`'s, `ChapterSummary`'s and
  `SummaryFile`'s docstrings, `summarize --synthesizer`'s help in the interface contract,
  `write()`'s signature in the services contract, and research R3 and R7.

**What the sixth review changed.** A sixth `/speckit-converge` found three gaps, none in what a
request does:
- **An interrupted summary logs its synthesis.** A summary's synthesis yields nothing until it
  ends, so no page can stop it midway, but Ctrl-C can stop `summarize --ensemble`. Once its
  synthesizer was asked, the request then logged no end, though it was billed for its finished
  steps. It logs `ensemble synthesis abandoned` now, as an answer does, with those steps' tokens
  and the step it was in, which an answer's stream never gives.
- **What the commands and the tab print on failure paths is tested.** The services' tests covered
  every outcome, but nothing checked `ask` when every member abstained, whose sentence no model
  streams and the command alone prints, or when the local model answered alone or failed too;
  `summarize` with a failed member or the local model alone; or the tab's report and a member's
  box when a summary step hit its token limit. The test for a failed member found the synthesis's
  start line saying "from 1 summaries"; it says "from 1 summary" now.

**What the seventh review changed.** A seventh `/speckit-converge` read the design records that the
earlier ones hadn't, and found only records that said what the code doesn't do. A panel's local
model was said to be absent in a benchmark, which builds no panel: it is always there now, and the
two checks for its absence, which could never be true, are gone. The validation guide quoted the
English abstention sentence for a question asked in Portuguese, and gave a summary's report line
the members' tokens, which their own lines give. The plan said `reindex-all`'s regeneration runs
inside its journaled operation; it runs after, under the library lock, as on `main`, and whether it
should be journaled is a question for its own bug (iss-0w9). The plan's file lists gained the five
files the work changed beyond them.

**On the stack.** On 2026-12-06 the branch's code ran in the app container beside `book_001`, with
the owner's panel passed to each command (`quickstart.md` § 3 to § 5, § 7 and § 8):
- **With the flag off nothing changed.** `doctor` printed what `main`'s had printed, except the GPU's
  memory in use, which moves from one run to the next. `ask --ensemble` was refused, saying the
  ensemble isn't enabled.
- **Questions.** A question on chapter 9 was answered by Sol in 4.5 s and by Opus in 8.8 s. Neon
  synthesized it in Portuguese, cited, in 38.8 s from the start. Its 1,892 generated tokens, mostly
  thinking, took longer than both members.
- **An abstention.** For a question the book doesn't answer, both members abstained. The request
  ended with the fixed sentence in 20.7 s, and Neon was never asked.
- **A summary.** Chapter 9's summary was synthesized from both members' summaries, with the
  chapter's text, in 51.9 s, and saved: 27 statements cited and 1 without a source.
  `reindex-all --regenerate-summaries` kept it, and both of its files' checksums were unchanged.
- **Another panel.** `gpt-oss:20b` and Sol, with Opus synthesizing, were synthesized from both
  answers. The notice set the local model apart and said that every member failing ends the
  request.
- **Refusals.** Each refusal ended the command with status 1: one member, a member twice, the
  synthesizer in the panel, a model not offered, and a panel named without the ensemble. The panel
  rules and a model not offered listed the models offered; a panel named without the ensemble said
  only that it belongs to the ensemble, a mistake in the command rather than in the names. Each
  startup error stopped the command too, naming its setting: `ENSEMBLE_ENABLED=maybe`, which says
  it takes true or false, and one member and the synthesizer in the panel, which list the models
  offered. The running app was untouched.
- **Failures.** When a member's provider didn't know the model, the other member's answer was
  synthesized alone. When the synthesizer failed, both answers were printed, but no final answer,
  and the command ended with status 1.
- **What was written.** There was no key in the logs or the library, and neither question's text in
  the logs. On 2026-12-07, after a question to a panel whose Claude member didn't exist, a search
  found no key in the logs, the library or the page Gradio serves, and in the logs no text of the
  question, of either answer, or of 200 lines of the book.

**Tabs that open on the ensemble** (`specs/015-ensemble-default`). The owner asked a question or a
summary of the ensemble far more often than of one model, and had to pick it again after every page
load. `ENSEMBLE_DEFAULT=true`, beside the flag, opens both tabs on it, with the default panel and
synthesizer. It departs from the rule above, and from Cloud models' "the user's choice each time,
not a setting left on", which constitution 3.2.0 amended for this case alone:
- **The choice is made once, and only for the page.** The notice says what goes to which provider
  before anything is sent, so the owner's choice in `.env` can stand in for a pick on each request
  there. The commands and a call to the tabs' HTTP API keep the local model unless they name
  another: a command can run from a script, and neither shows a notice before it sends.
- **A page-load event, not the dropdown's value.** Gradio publishes each component's value at build
  as the API's default for an input a call leaves out (`get_api_info`, `gradio/blocks.py`). So a
  Model built on Ensemble would send every API call that names no model to the cloud. A callable
  value does the same, since Gradio calls it once at build. The Model is built on the local model,
  and an event private to the API picks the ensemble on every load. In the same update, it shows
  the panel, the synthesizer and the notice, so that no request reaches the ensemble before its
  notice shows. A request sent before the page has loaded goes to the local model.
- **The Model is locked until the tab opens** (`.specify/bugs/page-load-keeps-pick`). The opening
  sets the Model whatever it holds, so a model picked between the page drawing and the opening's
  update arriving was replaced by Ensemble. The opening can't skip a pick instead: Gradio's client
  sends an event's inputs when the event starts, and the opening starts as the page mounts, before
  any pick, so it would always read the Model's value at build. That value is the local model, which
  a pick of it couldn't be told apart from anyway. So the Model is built with `interactive=False`
  when the tabs open on the ensemble, and the opening unlocks it in the same update that picks the
  ensemble. The lock lives in the browser only: the API's default and what a call may name stay as
  they were, and a request sent before the page has loaded still goes to the local model.
- **A mistake stops the app.** `ENSEMBLE_DEFAULT` is the one ensemble setting read with the flag
  off. `true` there, or any value but `true` and `false`, stops the app at startup, as the flag's
  own mistakes do, instead of a setting that does nothing without saying so.
- **No benchmark decided it.** Every option produces what it did, and only the one a tab opens on
  changes. An ensemble of cloud models can't be benchmarked anyway: benchmarks run on local models
  only.
- **The Summarization tab opens on `comprehensive`**, the owner's choice, whatever the ensemble's
  settings, and with no type when the configuration offers none by that name. A call to the tab's
  HTTP API that names no type gets `comprehensive` too, since Gradio takes the radio's value at
  build as its default: only the Model's default is held local, as only the model decides what
  leaves the machine. `summarize` keeps `standard`: the commands' defaults didn't change.
  `standard` had been the tab's opening type since the first version, and no decision recorded
  why.

## Obsidian vault (`specs/016-obsidian-vault`)

**The vault is the one host folder, by an amendment of the constitution (3.3.0).** A downloaded answer
or summary was one loose file at a time, and one kept only in the app container went with the next
`make up`. The free Obsidian app reads only a folder on the owner's machine, so the vault had to be
one, against Principle II's "nothing is kept in a volume or a host folder". The amendment allows that
one folder, and only for the owner's notes: nothing in the library reads it, and no library
operation, `reset-everything` included, touches it. Pruning the containers still leaves none of the
library behind. A second amendment (3.4.0) let the app add an answer at the end of a questions
file, keeping everything the file held, the one change to a file besides replacing a summary.

**The first layout was replaced once the owner read it in Obsidian.** The first implementation made,
at a book's first save, a folder and a note for every chapter, then a note for each summary type and
one for each answer, named by the minute it was saved. Read in Obsidian, a chapter's summary was hard
to find among them, and a book's answers were scattered across its chapters' folders. The owner
chose a book's folder with its card, a `Summaries` folder with one summary per chapter, and one file
with every question asked about the book; no name carries a date. Nothing migrates the first
layout's notes: its book note is a card, found by its checksum, and its other notes are ignored and
left as they were. It was never released, and the owner had emptied their vault.

**Saved when the owner asks, not automatically.** Every question and summary would otherwise become a
note, failed experiments and repeated questions included, and the vault would need the cleanup the
app is never allowed to do in it. "Save to vault" replaces the download in both tabs, as the owner
asked, and the members' answers and summaries keep their downloads: they aren't the final word.

**Without a vault, every answer can be downloaded.** Before, the Chat tab offered "Download the
answer" only with the ensemble on. The owner asked that the tabs offer downloads when no vault is
set, so a single model's answer gained the download too, and `/ask`'s outputs gained its three
components.

**One summary per chapter, replaced whatever its type, language or model.** The owner reads a
chapter through one summary: the first layout kept one per type, and the brief and the standard
summary of a chapter sat side by side, each out of date in its own way. The latest one asked for is
the one kept, and a summary in another language replaces the last one too, since keeping one per
language would let stale ones pile up unseen. The note is found by its `chapter` property, not its
name, so one the owner renamed, or moved within the book's folder, is still the one replaced. The
replacement takes the owner's edits to that note with it, which the README says: the book's card,
which the app never changes, is where the owner's thoughts go.

**One questions file per book, and one for the vault, filed by what was asked.** The owner reads a
book's questions as one running record, not as a file per question. An answer goes to its book's
file when the question was asked of that book, or of chapters of it; to the vault's when it was asked
of several books, even when the answer cites only one, as the owner chose: the question was about
the books together, and splitting it by what one answer happened to cite would scatter a comparison.
Only a question asked of the whole library is filed by what it cites: its book's file when every
citation is in one book, the vault's otherwise. The filters are kept with the answer from the moment
"Ask" was clicked: reading the dropdowns at the save would file it by whatever the owner chose since.
Only resolved citations count, never the numbers a model invented.

**An entry is made from the download's parts.** `answer_parts()` gives the question, the answer, the
source lines, the warning on invented numbers and the closing note, which the download joins as
before, byte for byte, and the entry joins under the question's `##` heading, with a line saying
what it was asked of and the date it was saved. Building the entry from the download's text would
mean finding its title and its sources section in a model's output. The answer's own headings move
two levels down, outside fenced code, so that a model's `#` or `##` sits under the question in
Obsidian's outline, not beside it; no other character changes.

**An answer is added by writing the file whole, once it's checked unchanged.** Principle II asks for
a questions file written whole or not at all, and `O_APPEND` isn't: a crash during the write leaves
part of an entry. So the app reads the file's bytes and its identity (inode, size, modification
time), writes them with the entry into a temporary file, reads the identity again, and renames the
temporary file into place only if nothing changed; otherwise it starts again, and refuses after
three tries. The bytes are never decoded, so the owner's text keeps every byte. Obsidian saves what
the owner types about two seconds after they stop, and merges a change made on disk into a note
open with unsaved edits, which users report can go wrong: the README says not to type in a
questions file while an answer is saved to it.

**Saves hold a lock on the vault's folder, not a lock file.** Two saves to one questions file, from
the tabs' server and a command run beside it, could each read the file before the other's rename,
and one entry would be lost. `fcntl.flock` on the vault's folder itself serializes them across
processes and threads for a whole save, and writes nothing; a lock file would be a file in the vault
the owner never saved. A file system that refuses the lock falls back to one inside the process.

**A book is found by its checksum, not its folder's name.** The checksum is the book's identity
(Principle II), while its ID changes when the library is emptied and rebuilt, which `make up` does
after any change. The book's card carries it, so a folder the owner renamed or moved keeps receiving
the book's notes. Two cards with one checksum refuse the save, naming both, rather than pick one:
picking could replace a summary in a folder the owner meant to retire. The same holds for two
summaries of one chapter, and two questions files of one book or of the vault. A note belongs to the
nearest folder above it that holds a card, so a book's folder moved inside another's keeps its notes
apart.

**Nothing is deleted, and a note is written whole or not at all.** A note goes through a hidden
temporary file in its own folder, synced, then renamed into place: a crash leaves the old note or
the new one, and Obsidian never reads half of one. A new note takes its name through a hard link,
which fails rather than replace a file that appeared since the scan; a file system that refuses hard
links falls back to a check and a rename under a lock. An answer added to a questions file goes
through the same temporary file and rename. The only file ever removed is the app's own temporary
file, after a failure.

**Startup checks the vault without writing to it.** A probe file would be a write the owner didn't
ask for. The check reads the folder's mode instead (`os.access`), and the mount itself refuses a
missing folder (`create_host_path: false`), so a typo in `OBSIDIAN_VAULT` stops `make up` rather
than create a folder in the wrong place, or leave the tabs silently without a vault.

**The mount comes from `make up`, through a second Compose file.** Compose can't drop a volume entry
when a variable is empty, and an empty bind source is an error. `docker-compose.vault.yml` holds the
mount, and `make up` adds it only when the setting holds a path, as Compose resolves it; nothing of
`config --environment`, which holds the API keys too, is printed. A plain `docker compose up` starts
the app without the vault, which is what an unset vault means.

**`TZ` sets the time in the notes, and the properties carry no offset.** A summary's `saved` property
and an entry's closing line carry the date and time it was saved, and in UTC an answer saved at
22:00 in São Paulo would carry the next day's date. No name carries one. Obsidian's date-time property takes `2020-08-21T10:30:00`, with no offset, so a value
with one would show as text. Logs, the catalog and benchmarks already write UTC explicitly, so `TZ`
changes nothing else. A zone the container doesn't know stops it at startup.

**The properties are written by the app, not by PyYAML.** PyYAML writes a date-time with a space,
`2026-12-11 22:14:05`, and quotes the `T` form as text, where Obsidian writes and expects
`2026-12-11T22:14:05`. The app writes the frontmatter itself: text and links double-quoted, as
Obsidian's help asks of links, numbers and checkboxes plain, and lists one item a line, as Obsidian
writes them. A test reads each note back through YAML.

**An answer's file says which numbers point to no passage.** The tab has always warned, under an
answer's sources, of a number the model cited that matches no passage it was given, but the download
left the warning out. Away from the tab, in a download or a vault note, the number then looked like a
citation whose source was missing. `gpt-oss:20b` ended a Chat answer with `[1][6]`, and no passage
was the sixth: the note showed `[6]` with nothing to say it pointed nowhere. The file now carries the tab's own line,
from one function that the tab, the download and the note share.

**Links are paths from the vault's root.** Every book has its `Questions and answers`, and its
summaries are named by chapter, so two books each have their "01 Introduction": a link by name alone
would point at whichever Obsidian found first. An entry links a chapter's summary only when the vault
holds one, so that every link the app writes leads to a note.

**The save isn't in the HTTP API.** The save's click is private: a script would get no status line
to say where the note went. Scripts save through `ask --vault` and `summarize --vault`, which check
the vault before any model call, so no cloud request is spent on an answer that couldn't be kept.

**Obsidian Sync syncs the vault from the desktop app, not from the app.** The owner asked that a
saved note sync through Obsidian Sync when they have a plan, and stay local when they don't or it
expires. The desktop app's Sync already does both: it syncs every file written into the vault's
folder, whoever wrote it, and when a plan lapses it stops, leaving the notes in the folder. Obsidian
Headless (`obsidian-headless` 0.0.14, open beta), run by the app container after each save, was
considered and rejected. It syncs both ways, or only downloads, and has no mode that only uploads,
so each save would also write into the vault the edits and deletions made on other devices, which
Principle II forbids the app. Obsidian's help says not to run it and the desktop app's Sync on the
same device, and the owner reads the vault in the desktop app on this one. With it, edits made in
Obsidian here would sync only at the next save. Its sync state would live in the app container,
which `make up` recreates. And it adds Node 22 and a closed-source package to the image. So a save
is still a local write, the app sends nothing to Obsidian, and nothing in it knows about Sync.

## Library lifecycle

**Chunks carry a book revision.** A replacement is indexed next to the live revision and one SQLite
transaction swaps them, so no search ever sees a mix, and a failure changes nothing. Record IDs
carry the revision, and `chunk_id` stays the stable ID from the spec.

**`source.json` sits next to each original.** The spec's section 8.5 clears the catalog on an index
reset and still promises a rebuild without uploading, while 8.6 reads books from the catalog. This
resolves it: a rebuild adopts originals back, with their IDs.

**Index versions are never reused,** even after `reset-everything`. A running server identifies an
index by its version, and must not mistake a new one for the one it has cached.

**Confirmations are checked in the service layer**, so Gradio and the commands can't differ.

**A journal entry closes only when the work, or its undoing, has really finished.** Cleanup that
fails is treated like a crash, so the entry stays open and recovery takes over at the next start.
A catch-all `finally` here once closed entries for work that had failed, which left half-deleted
books with nothing to finish the job.

**ChromaDB is checked before a change starts, inside the library lock.** With it down, a reset used
to fail halfway, stay journaled and run again by itself on the next start, long after anyone
remembered asking for it. Refusing up front means a change either starts on a working stack or
doesn't start at all.

**Recovery decides from the catalog whether a swap happened.** A crash between the swap and its
cleanup has to finish the job, while one before the swap has to undo it, and the revision in the
catalog is what tells them apart.

**Saving a summary is a change to the library** (`.specify/bugs/summaries-journal`). A saved
summary is library data: removing, replacing or resetting a book deletes it, and `reindex-all
--regenerate-summaries` writes it again. Yet `summarize --save` wrote its two files itself, with no
lock and no journal entry. A book removed or replaced while its summary was being made got the
summary of the text that went away back, and after `reset-everything`, which hands the book IDs out
again, one book's summary could be filed under another. A process stopped between the two files
left a summary without its record, and every later `--regenerate-summaries` failed on it after its
new index had gone live. So each save is journaled on its own, its files written in full beside
their places and moved in, the record first: recovery finishes a save whose text is the only file
still waiting, and otherwise deletes what waits, leaving the summary saved before it as it was.

**`summarize --save` holds the library while the summary is made, not only while it's written.**
That is about 104 s with gpt-oss, and longer for an ensemble, during which additions, replacements
and removals are refused. Taking the lock only for the write would have left the library free, but
a save refused at the end loses minutes of work, and a cloud model's billed tokens, and every
summary would have had to carry the checksum of the text it was made from to be checked against.
Holding it throughout refuses a busy library before any model is called, as `--regenerate-summaries`
already held it for all of its summaries. Questions, and summaries that aren't saved, take no lock.

**Regeneration runs after the rebuild's journal entry closes**, under the same lock, each summary in
an entry of its own. The rebuild is live at the switch, and recovery calls no model, so an entry kept
open until the summaries were done would leave recovery nothing it could finish. A regeneration cut
short leaves every summary whole, the old or the new, as one that failed does, and the next
`--regenerate-summaries` writes them again. A summary whose record can't be read is reported among
the failed, instead of ending the command after the switch.

**What an operation counts follows how long its stages take** (specs/004-library-progress). Timed on
the four benchmark books: chunks are embedded at 0.2 to 0.3 s a batch of 16, so they are counted.
A Markdown book's text is extracted in a tenth of a second or less, so extraction shows no count: a
count would be gone before it could be read. Until v0.5.0 a PDF's pages were counted, at 0.07 to
0.09 s a page. A removal and the resets took 0.05 to 0.10 s, so they show their steps by name,
without a count. Books took 3.1 to 39 s each, and a saved summary about 104 s with gpt-oss, varying
with its chapter's length, so a reindex counts them without a time left: the pace of those done
says little about those left.

**The time left is the weighted median of a stage's pace,** shown once the stage has run 3 s and
done a tenth of its items, and counting down between advances. In one run, one of *Think Python*'s
27 batches took 8.4 s against 0.2 to 0.3 s for the others. A mean carries such a stall to the end
of the stage, three times off halfway through when it comes early; a median doesn't move. A
time left for the whole operation, from paces kept across operations, was left out: the stage
lines in the log are where it would start from.

**The operation runs in a thread of its own, and the tab polls its progress.** Gradio's progress
bar draws over an event's outputs, and the Library tab's events had none, so its
`progress(0, desc=…)` calls most likely showed nowhere; it also estimates the whole operation from
the event's earlier runs, and disappears when the event ends. The service can't be a generator
instead: the library lock belongs to the thread that took it, and `operation()`'s log context,
a context variable set at the start and reset at the end, can't be reset across the worker threads
that run a Gradio generator's steps, each in a context of its own. So the handler starts the call
in a daemon thread, as Gradio's own worker threads
are, and renders `Progress.snapshot()` every half second. A page closed midway only stops the
polling: the operation runs to its end.

**Nothing in the progress raises into an operation.** `add_book` turns any exception from
ingestion into a failed book, so a display that broke would fail the book. A sink that raises is
logged and dropped, and a stage that wasn't declared, or a count past its total, is a warning. A
unit test runs every operation with a `Progress` and fails on such a warning, and compares each
operation, and each stage failing in turn, with the same one run without progress: the same
files, rows, vectors, collections and journal calls.

**The seven buttons are disabled by an event of their own, and enabled on success and on
failure.** Gradio's `then` doesn't run after an error, the same reason the list of books
refreshes on both. The operation's event keeps its `api_name`, so `gradio_client` calls it as
before; its outputs gain the progress area.

**Removing the earlier failed attempt of a file is not a stage of its addition.** It runs in a
journal entry of its own, before the addition's operation begins, where its stage line couldn't
carry the operation's execution ID. It takes moments.

**The commands print their progress to the error stream.** `reindex-all` printed its "Indexing …"
lines to standard output; they moved, so standard output holds each command's result only.

**Measured against `main` on the four benchmark books** (three runs each,
`library_progress_20261112T174811290268Z` and `…T181157104518Z`): the extracted, normalized and chunk
files came out byte for byte the same; no operation got slower beyond its spread, adding *Think
Python* taking 27.47 s against 28.27 and a reindex 53.37 against 54.69; 417 of 421 times left were
within half and double the time actually left; and every operation's stages added up to it within
0.036 s.

## Evaluation

**Relevance is stored as evidence quotes, not chunk IDs.** The spec asks for "relevant source
chunks", but IDs change with every chunk size, and comparing chunk sizes is one of the experiments.
A quote finds its chunks under any configuration, and the validator proves it is in the book.

**Citation accuracy means reaching the evidence.** A passage without the gold quote can still
support a claim, so a share of "correct" citations would punish correct answers.

**Experiments run in their own workspace**, on separate files and `bench_*` collections, so that
nothing they do can reach the real library.

**RAGAS sends no analytics, and its switch is in the code.** RAGAS posts usage events to its
authors, at `t.explodinggradients.com`, unless `RAGAS_DO_NOT_TRACK` is `true`. It sends one when
the judge's embeddings are built and one for each embedding request while the judge scores. Each
carries a persistent random ID, the RAGAS version and the embedding model's name, but no book text,
question, answer or key. Nothing set the switch, so every generation run sent them until
`.specify/bugs/ragas-analytics`, against Principle I: nothing contacts a third party nobody chose.
The other libraries' telemetry was off from the first image: ChromaDB's in the client's settings
(`app/storage/chroma.py`), Hugging Face's and Gradio's in the Dockerfile. RAGAS's is set in
`app/evaluation/__init__.py`, which runs before any module that imports RAGAS. It is in code, not
the Dockerfile, for two reasons: the unit tests and CI import RAGAS outside the image, and RAGAS
reads the switch only once, so it has to be set before then. It is set outright, not as a
default, so a value left in the environment can't turn the analytics back on.

**The benchmark's files left the repository.** The owner removed `benchmarks/` with the volumes, as
the folder was mounted into the app with them, and its result files went too. The experiments are
still in commit `c7bb785`. The dataset's last version, whose books became Markdown in v0.5.0, is in
`specs/005-markdown-only/benchmarks/`, with the experiment that compared it with the originals:
recorded where it was made, so that its corrected quotes and the checksum its results carry point
at files. The README's Benchmarks section restores
both, and `docs/benchmark-results.md` remains the record of what the runs found. The runner, the
metrics and the report stay, with the unit tests of how they work, which now write their own
datasets. The tests of the removed files went with them: that the experiments covered every
comparison of the spec, that each variant was a valid configuration, and that the dataset held its
90 questions.

**nDCG gives credit per quote, against a real ideal order.** Counting chunks made two quotes in one
chunk unable to reach 1, which penalized large chunks for holding more of the evidence, in the very
experiment that compares chunk sizes.

**The validator is stricter than the resolver.** A quote has to be in the book exactly as written
for `validate-benchmark` to pass, while resolving evidence under another chunking tolerates a
boundary cutting through it. Accepting half a quote at validation hid quotes that were simply wrong.

**A judge has to prove itself before its scores mean anything.** Four bugs in this project gave
believable numbers, and none of them raised an error:

- RAGAS went through Ollama's OpenAI-compatible endpoint, which can't set `num_ctx`. It ran at 4096
  tokens and silently cut prompts to about 2000, so most long answers failed and some of the ones
  that didn't were scored against part of their sources. `ProviderLLM` sends RAGAS through this
  project's own provider instead, and refuses a prompt that doesn't fit.
- At `low` reasoning, the summary judge copied the sample values from its prompt without reading
  the summary: its entire reasoning was "Likely poor". Every rating of every model came out 0.0.
  Prompts no longer show sample values.
- Exact comparison made Docling look as if it had lost 82% of a book's structure, because it keeps
  the `1.1` that the book's outline leaves out.
- The extraction benchmark reported full coverage of *Think Python*'s headings while 20 of its
  "Glossary", "Exercises" and "Debugging" headings had been dropped as running heads: it checked each
  title against the set of headings left, and every one of them survived somewhere else.

So before trusting a judge, check that it can separate cases whose answer is known: the correct
answer from an invented one, and a real summary from a distorted one and from another chapter's.

**Reasoning is set per judge, because the two kinds of judge need different things.** The rubric
is one prompt asking for four opinions, and needs `medium`: at `low` it doesn't read, and at `high`
reasoning eats the whole token limit and no verdict comes out. RAGAS asks small structured questions
with worked examples, so it needs only `low`: on answers built to have a known faithfulness it gave
1.00 for verbatim text, 0.64 for half-invented and 0.00 for invented, while `medium` took up to seven
times as long and sometimes reasoned until it hit the limit, even at 9000 tokens.

**A judge's JSON gets one repair, and a retry samples.** 14 of the 16 scores missing from the first
full generation run were `gpt-oss` ending a list of statements with `"...last."}`, without its `]`.
The judge runs at temperature 0, where decoding is greedy, so retries that only changed the seed got
the same broken reply three times. `read_verdict` now closes a list left open when its object
closes, and repairs nothing else: a reply cut off at its limit stays unreadable, instead of becoming
a shorter verdict. Retries sample, at temperature 0.5.

**The summary judge reads only what the model wrote.** The references after a summary quote the
opening of each passage it cites, up to 1,900 characters of the book's own words, and both the
rubric and coverage could credit them to the model. Coverage is also left out unless every key
point got a verdict: a share of the rest would be a share of a different list.

**Answer relevance asks for one question.** RAGAS sends its prompt three times by default, and a
judge decoding greedily answers it three times the same: two calls per answer, for nothing.

**The RAGAS judge keeps one event loop, and the benchmark closes it.** RAGAS's metrics are async,
and the judge's embeddings go through one `AsyncOpenAI` client, whose pooled connections belong
to the loop that opened them. Each metric used to run in its own `asyncio.run`, which closes its
loop: relevance then reused the connection correctness had left, and failed with "Event loop is
closed". openai retried any exception until 3.14.1, which hid the fault at the cost of a retry
per call. From 3.14.1 on, relevance went unscored in every answer of specs/013's runs
(`.specify/bugs/relevance-event-loop`). Now the judge runs every metric in one `asyncio.Runner`,
with each run's own copy of the context so that its log lines keep the running operation's
fields, and `close()` closes the client in that loop, then the loop.

**The RAGAS judge is built before any model answers.** It imports ragas lazily, so that only a
generation benchmark loads it and LangChain, and it used to do so at its first score, after a
variant had answered every question. A judge that couldn't be built, as when a ragas release
dropped what `ragas_llm.py` imports (iss-30k), ended the run there with a traceback, the
generation time spent and nothing written (`.specify/bugs/judge-build-failure`). Now a generation
run builds it right after opening its workspace, and one that can't be built stops the command
with `error: The RAGAS judge can't be built: …`, before any model is called. A metric that fails
on one answer is still left out and counted: that is a sample, while a judge that can't be built
is the environment, and a run that can't judge can't measure what it is for.

**A result records every installed package.** Its `packages` listed seven, written down by hand in
milestone 8: the judge's `instructor` and `openai`, the Ollama integrations every model call and
embedding goes through, and the packages behind lexical retrieval, the language metric, ingestion
and token counts were all installed already, and all left out. openai 3.14.1 stopped retrying the
judge's reused connection, and every answer of specs/013's two generation runs went without
relevance, with nothing in their results to say which openai they ran
(`.specify/bugs/judge-packages`). Now `packages` holds the versions read first when two runs
differ, the ones a result's numbers pass through, and `installed` every installed distribution,
under its normalized name, so that a version no one thought to list can still be found.

**Every cold start loads from the file cache.** Each model loads once before it is measured.
Before, its first context size also timed the disk, so 16K looked faster to load than 8K.

**A workspace is rebuilt when its index no longer matches.** The fingerprint that guards the real
library, including the embedding model's digest, guards workspaces too. A new workspace first
clears its prefix on the server, since one deleted by hand leaves collections that its first index
would otherwise fill again. Code changes can't be detected: after changing ingestion, delete
`benchmarks/workspace`.

**Generation rows record how much of the evidence reached the model.** Abstention quality counts
an abstention on an answerable question as wrong even when retrieval never brought the evidence,
and then abstaining is exactly what the prompt asks for. `evidence_in_context` tells the two apart.

**Retrieval rows record what was retrieved.** Each lists, by chunk ID, its ranking, every passage
the search considered in the order its scores read, and its context, the passages kept. Without
them, the publisher-back-matter fix couldn't read what had outranked the evidence on `main`, only
infer it, and its report left that as a follow-up: Principle VI reads rows before concluding, and
a retrieval row held nothing to read but its scores. IDs and not texts, as the owner asked: an ID
tells the book, the chapter's position and the chunk's place, and the run's commit and books give
the text again. An ID holds within its run only, since another chunk size or ingestion renumbers
the chunks, so `devtools/compare_runs.py` shows each run's IDs under its own label and never
matches them across runs. Relevance stays stored as quotes. For a question that moved, the
comparison reads each run down to the lowest-ranked evidence among the first ten, or to the first
piece of evidence when none is there. The scores that decide whether a question moved read no
deeper, and `on_liberty_conceptual_01` moved below its first piece of evidence: its MRR was 1.0 in
both runs of the fix's check, while on `main` three of its seven quotes ranked sixth to tenth.

**`peak_vram_mb` waits for the GPU, not for Ollama's model list.** A model leaves the list some
200 ms before its memory is free, and the list's own figures are unreliable (1.4 GB reported for a
model holding 9.1 GB). Without waiting, one model's memory was reported as the next one's peak. It
reads the whole machine, since Ollama is in another container, so `idle_*` records what was already
in use: a model's cost is its peak minus that.

**A novel's key points state one event each.** The first key points for *Quincas Borba* packed
three or four details into each event, and the coverage judge rejected a point for any one of them
missing, although its prompt says secondary details may be: "Sofia covers his mouth" sank a point
whose debt confession was there. A summary that, read closely, covered about 7 of 10 points scored
0.2, the same as one written in the wrong language that got the chapter's main event wrong. With
one event per point, condensed from the same points without adding to them, the two scored 0.6 and
0.3, and each chapter's summary still scored 0.0 against the other chapter's points. The points
use the book's spelling now (Sophia, Maria Benedicta), although spelling alone changed nothing.
Questions keep the modern one, as a reader would type it.

**Context recall equals Recall@5 here, by construction.** Both ask how much of the evidence is in
the same five passages. They would differ only with a final context of another size, so the
duplicate column is expected, not a bug.

## Process

**Spec Kit drives every change after v0.1.0.** `.TASK/task.md` specified the whole first version,
built one milestone at a time. Its milestones are done, and what the benchmarks left to do
(Recommendations and Known limitations in `docs/benchmark-results.md`) is a list of separate
changes. Each one gets its own record now: a spec, a plan and tasks for a feature, a diagnosis and a
test report for a bug, and evidence with a verdict for an idea.

**Two integrations are committed, Claude Code's and Codex's.** The project has to stay usable from
any agent. Codex's skills go to `.agents/skills/`, which Cursor, Gemini CLI, Copilot, OpenCode and
others read too, so a fresh clone works in all of them with nothing to install. Spec Kit's mode for
mixed teams, committing with `--integration none` and switching agents locally, would cost a switch
before every commit.

**Extension skills reach Codex by making it the default for a moment.** `specify extension add`
renders an extension's skills for the default integration only (Spec Kit issue #2948): installed
with Claude as the default, the bug and assessment skills were in `.claude/skills/` and missing from
`.agents/skills/`. `specify integration use codex` renders them, and switching back to Claude
changed nothing else, every other file byte for byte. `make speckit-upgrade` does the same after
each upgrade. The switch has one side effect: `integration use` rewrites the shared scripts in
`.specify/scripts/bash/` without their executable bit, so they were committed that way, and the
first `/speckit-specify` failed with "Permission denied". The target puts the bit back, and git
records it. It also answers `specify extension update`'s question itself. The question only comes
when an extension has an update, and the command has no `--yes`: when `assess` 1.0.3 came out, an
agent's run, without a terminal, read end of input, aborted, and stopped the target before the
switch and the chmod. The target answers yes once, for a person in a terminal too, so nobody is
asked, and a second question would still stop it. An update nobody wants is undone afterwards,
like anything else the target regenerates: the files it changed are restored, and the ones it
added, such as a new command's skills, are deleted, since `git restore` leaves them.

**In Claude Code, only the user can start a core skill.** Installed with `--no-model-invocation`,
Claude doesn't start a specification on its own when asked for a small change, and nine skill
descriptions stay out of its context. Extension skills can't be restricted this way, because Spec
Kit's mandatory hooks rely on the model invoking them. Neither can Codex's copies: Spec Kit's Codex
integration has no such option, so `AGENTS.md` asks the other agents to keep to the rule.

**No git extension.** It names branches `{number}-{slug}` under one fixed prefix, while branches
here are named by type (`feat/…`, `fix/…`). Its automatic commits, such as `[Spec Kit] Add
specification`, would fail the commit-msg hook. Spec Kit doesn't need it: the active feature is
recorded in `.specify/feature.json`, not read from the branch.

**No agent-context extension.** It keeps a generated block in the agent's instruction file, and
`AGENTS.md` is written by hand, with `CLAUDE.md` only importing it.

**The rules live in the constitution, which `AGENTS.md` imports.** Plan, tasks, analyze and converge
check their work against `.specify/memory/constitution.md`, but the bug commands never read it and
the assessment ones hardly do. So `AGENTS.md` imports it, which Claude follows, and tells other
agents to read it. The rules that used to be in `AGENTS.md` moved there: two copies would disagree
sooner or later.

**No template overrides yet.** An override in `.specify/templates/overrides/` replaces the whole
template, so each one would stop following upstream changes. The constitution carries this
project's checks instead, and an override waits for a change that shows a template missing
something the constitution can't supply.

**A delivered spec is history.** Its `specs/NNN-*` directory isn't edited again: a later change gets
a new one. What stays true goes to the README, and why to this file, as before.

**Spec Kit's CLI is a dev dependency.** `uv.lock` pins it as it pins commitizen, `make install`
installs it, and `make update` upgrades it with everything else. It added twelve packages and
changed the version of none, and the image installs no dev dependencies.

**The whitespace fixers skip Spec Kit's files.** It writes some of them without a final newline.
Fixed, they would no longer match the hashes Spec Kit recorded, and `specify integration upgrade`
refuses to replace files it takes for local edits.

### Beads, the backlog (`specs/010-beads-issue-tracking`)

Spec Kit records how each change was handled, but nothing recorded what was still to be handled.
A fix report's Follow-ups were read only by whoever opened that report, and what an agent noticed
in passing was fixed on the spot or lost. [Beads](https://beads.gascity.com) (`bd` 1.3.4) is now
the backlog, and Spec Kit stays the record.

**One private tracker for all of the owner's projects, not this repository's `origin`.** By
default, beads syncs its Dolt database to the repository's own `origin`, under `refs/dolt/data`.
Anyone can fetch every ref of a public repository, so every issue would be public, vulnerabilities
among them. `local-book-rag` was public, private for a few hours on 2026-11-26, and public again.
The issues live in `guimassoqueto/issues`, private, which the owner's other repositories share,
and this one keeps no issue data whatever its visibility.

**Reached through `.beads/redirect`, written by `make beads`.** A redirect in `.beads/` sends every
`bd` started in the clone, and in its linked worktrees, to the tracker's clone beside it. A
relative path counts from the repository's root. Beads keeps the file local, and so does the
`.gitignore`. `BEADS_DIR`, which beads documents for a shared tracker, lives in a shell profile,
which an agent started elsewhere doesn't see. `bd init` here was never an option: it commits its
files to the current branch, and wires this repository's `origin` as the remote. So `make beads`
refuses to run when `.beads/` holds a database.

**Which repository a bead belongs to is a label, `repo:<name>`.** A beads store has a single issue
prefix, so a prefix per repository would need explicit IDs or routes to other stores. Every
listing an agent makes filters on the label.

**`idea` and `vulnerability` are custom types.** Beads' `bug`, `feature` and `chore` cover three of
the flows. A `security` label would be easy to leave out, and `bd ready -t` couldn't select it.
Beads' `spike` is time-boxed research, not an idea for an assessment to weigh. The types are stored
in the database, so every clone has them.

**A bead closes in the first session that sees its pull request merged, not in CI.** This
repository's workflows would need a credential to the private tracker, in a repository that is
public. Beads are picked up with `--status in_progress`, not `--claim`. A claim takes a lease of a
few minutes, kept alive by `bd heartbeat` and reaped by `bd reclaim`, which suits short-lived
workers under a supervisor. A change here lasts days.

**`.beads/PRIME.md` replaces beads' session text.** The default says "Use beads for ALL task
tracking", against `tasks.md` staying the one list of a feature's tasks. It also says not to use
the agents' own memory files. A `PRIME.md` in the clone's `.beads` wins over the default and over
the tracker's. It holds the commands, and `AGENTS.md`, Issues, the rules, so the two can't
disagree. `bd prime` reads `PRIME.md` only from the directory it runs in. From `app/`, it gave the
default text, so the hook runs it from the repository's root.

**The hooks are written by hand, through `devtools/beads-hook.sh`.** `bd setup claude` writes a
section into `CLAUDE.md`, which only imports `AGENTS.md`. `bd setup codex` writes a managed
section into `AGENTS.md` and a beads skill into `.agents/skills/`, both carrying the default text.
So `.claude/settings.json` and `.codex/` take the shapes beads documents for manual setup, and call
one script. Without `bd` 1.3.4, or without a tracker, the script tells the session why, and always
exits 0, so a session starts whatever beads' state. It is tested with a stand-in `bd`, so
`make test` needs no beads. Codex wasn't installed on the owner's machine, so its hook was checked
by running it by hand. Nothing of the integration is in a file Spec Kit generates: the skills in
`.claude/skills/speckit-*` and `.agents/skills/speckit-*`, and `.specify/` but for the constitution
and the records. After `make speckit-upgrade` regenerated them, the hook still served `PRIME.md`.

**No beads git hooks.** With the Dolt backend, issue data never travels in commits, and beads' git
hooks only chain the others and add agent trailers. pre-commit keeps `.git/hooks` as it was.

**No auto-push.** Beads keeps it opt-in, because concurrent pushes to a git remote can corrupt or
strand its history. A session pulls at its start and pushes at its end.

**A vulnerability's path depends on the repository's visibility, as `main`'s protection does.**
Repository security advisories exist only on public repositories. While this one is public, a
vulnerability is fixed in an advisory's temporary private fork. Status checks don't run there, and
GitHub doesn't enforce the target branch's rules when the advisory merges. A trial on 2026-11-26
kept a phrase in the fork's branch and pull request, and found it nowhere in the public repository.
Closing the advisory unpublished left the fork, which has to be deleted by hand. While it is private,
nothing in it is public, and the usual bug flow does. The same switch decides whether `main` is
protected. GitHub Free enforces `protect-main` on public repositories only, and while the
repository was private, the API refused to read it and `main` took direct pushes.

**Neither tasks nor beads are mirrored.** A feature's tasks stay in `tasks.md`, which implement and
converge check off: copied into beads, the two lists would drift apart. Beads aren't mirrored to
GitHub Issues either (`bd github sync`), which would need a token on each machine and conflict when
both sides are edited.

**The tracker started with the open backlog.** The three fix reports' Follow-ups and
`docs/benchmark-results.md`'s Recommendations and Known limitations held 25 items. Four were done
or moot, and three pairs were duplicates, so 18 became beads, each with the place it was listed in
`found_in`. The reports themselves weren't edited.

## Removed with PDF and EPUB (v0.5.0)

The library reads Markdown only since v0.5.0 (Ingestion). These decisions explained the readers
that went, each with the failure that taught it.

- **Running heads were recognized by their page numbers**: "10.13. Debugging 99" is unique to its
  section and never repeats, but its number follows the page at a fixed distance.
- **Each table-of-contents entry claimed one heading, exact matches first**: otherwise "Tuples are
  immutable" overwrote the heading "Tuples", and the chapter's text went to the one before.
- **A heading the outline named on its page was never a running head**: 20 of *Think Python*'s
  "Glossary", "Exercises" and "Debugging" headings had been dropped as running heads.
- **Docling, with OCR for scanned PDFs, was the alternative PDF reader**: its layout models were
  slower than PyMuPDF and suited complex layouts.

## Removed: the chapter quiz (v0.6.0)

**The chapter quiz was removed in v0.6.0** (`specs/006-remove-chapter-quiz`). Its tab, added in
v0.3.0 (`specs/003-chapter-quiz`), wrote a multiple-choice quiz on a chapter or a whole book, one
question per passage. The owner tried it for a while, didn't use it, and wasn't satisfied with it,
and its measurements agreed:
- **Keys the passage doesn't state.** About a quarter of gpt-oss's keys weren't stated by their
  passage: the agent's reading, never reviewed, found 65 of 88 sound, against a target of 90%. The
  key check meant to catch the others never proved itself, so it shipped switched off.
- **The right answer stood out.** It was the longest option in about half the questions, 53%
  against a target of 35%.

Improving it would have taken the key check's proof and a rule against a key that stands out by its
length. The owner chose to remove it instead, so both follow-ups were dropped. The tab, the service,
the writer and its prompts, the key check, the `generation.quiz` settings, the `quiz` and
`quiz_check` experiment kinds with their metrics, and the provider factory's per-task model and
reasoning, which only the key check used, all went. Its decisions were deleted rather than
shortened. Their reasoning stays in `specs/003-chapter-quiz`, in the assessment that led to it
(`.specify/assessments/chapter-quiz/`), and in the code at the tag `v0.5.0`, the last release with
the quiz. What it taught that still applies stayed where it applies: the stop on SIGTERM and
Gradio's cache sweep (Infrastructure), and the Library tab's operation thread (Library
lifecycle).

## Removed: gemma4 and the qwen LLMs (v0.14.0)

**gemma4:12b, qwen3.5:9b and qwen3:14b were removed in v0.14.0** (`specs/014-one-local-llm`), with
the benchmark's ensemble variants. They were the local LLMs the benchmarks compared with
`gpt-oss:20b`, each with its profile in `config/models.yaml`, so that switching to one took a line.
gemma4:12b came closest, and a rule fixed before its confirmation runs kept `gpt-oss:20b` the
default (`specs/002-gemma4-default-llm`). The ensemble variants set a panel of gemma4:12b and
qwen3.5:9b, with `gpt-oss:20b` synthesizing, against each of the three alone
(`specs/013-llm-ensemble`). On 2026-12-10 the owner decided that gemma4:12b, which wasn't used,
would go, and that `gpt-oss:20b` would be the only local LLM. What went:
- **The three profiles.** A configuration or an experiment that names one of the models stops at
  startup, as any local model without a profile does, and `pull-models --all` pulls `gpt-oss:20b`
  and the two embedding models.
- **The devtool `devtools/default_llm.py`**, which ran `specs/002`'s comparison, with its tests and
  its two experiments, `default_llm_generation` and `default_llm_summarization`.
- **The reply check's proof**: `tests/integration/test_generation.py` had each local model whose
  profile checks its replies read those labeled in `tests/integration/abstention_cases.yaml`, and
  no local model's profile checks them now.
- **The benchmark's ensemble variants.** A variant that sets `ensemble` is refused as an unknown
  field, and a result no longer records one: benchmarks run local models only, and one local LLM
  can't form a panel.
- **The variants that ran the three models** in `generation`, `summarization` and `performance`,
  whose last versions, running `gpt-oss:20b` alone, are in `specs/014-one-local-llm/benchmarks/`.

What their failures taught stayed, worded without them, since it still explains code: the marker
read with any dash and in translation, the marker rule and the reply check, which is on for the
Claude models (Generation), the summary headings given already translated, a profile's reasoning
switch, and the language named in the answering prompt. The ensemble in the application stayed too
(Ensembles): it runs on the cloud models, with `gpt-oss:20b` as a member or the synthesizer when a
request names it, and needs no second local LLM. The decisions that explained only what went were
deleted rather than shortened: the default LLM's rule and its conditions, and the entries on the
benchmark's ensemble variants. `docs/benchmark-results.md` lost the runs that compared the models
and the local ensemble's. Their reasoning stays in `specs/002-gemma4-default-llm`,
`specs/013-llm-ensemble` and `.specify/bugs/unmarked-abstentions`, and the code, the profiles and
both documents as they were are at the tag `v0.13.7`, the last release with the models.

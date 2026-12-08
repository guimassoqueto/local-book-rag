# Quickstart: checking the ensemble

The checks that prove the feature, in order. Each section names the success criteria it covers.
The contracts give the exact words to expect; this guide says where to look.

## 0. Before anything

- **The providers' settings** are in `.env` as they are now: Anthropic's, OpenAI's and Google's
  keys, with `claude-opus-5-5`, `gpt-6.2-sol` and `gemini-4-neon` among their allowed models. The
  ensemble's three settings go into `.env` only in § 6.
- **Costs.** §§ 2, 5, 6 and 7 send paid requests: each ensemble answer bills Opus, Sol and Neon,
  plus Anthropic's reply check, and each summary reads the chapter three times. Well under five
  dollars in all, most of it in § 2's syntheses by the Opus models.
- **The library is kept through § 5.** §§ 1 and 2 don't touch the stack. § 3 puts the change into
  the running container, which keeps `book_001`, *A Era das Revoluções*. **§ 6 recreates the app
  container, which deletes what it holds** (Principle II):
  - the library: `book_001`, and every summary saved from it, whichever model wrote it;
  - the logs;
  - the tokenizers and the reranker's weights it downloaded;
  - its copy of `benchmarks/`.

  ChromaDB and Ollama keep their data. § 6 copies the book's original out first.
- **The benchmark (§ 9)** keeps the GPU for about two and a half hours.

## 1. Unit tests and lint (SC-001, SC-003, SC-004, SC-007, SC-008, SC-009, SC-012)

```bash
make lint-check
make test
```

Expected: both clean. Among the tests:
- the settings, with the flag on, off, unset and invalid, and every startup refusal;
- the panel's rules, per request;
- the members asked at the same time, the slower at 3 s, the synthesizer asked before 3.5 s;
- the outcomes, and the synthesis prompt's anonymity and recorded order;
- every failure rule, the streamed accordions and a failed member's text withdrawn;
- the files the tabs download, the final one's and each member's, and when there is none;
- the saved record, and its regeneration;
- the fake provider kind as a member and as the synthesizer;
- the benchmark's ensemble variants, and their refusal of a cloud model.

The existing tests of the question-answering and summarization services pass unchanged (research.md
R13).

## 2. The synthesis on the real models, before the stack (SC-005, FR-039, Principle V)

On the host, with `.env`'s settings and the owner's panel exported into this shell only:

```bash
set -a; . ./.env; set +a
export ENSEMBLE_ENABLED=true ENSEMBLE_MEMBERS=claude-opus-5-5,gpt-6.2-sol ENSEMBLE_SYNTHESIZER=gemini-4-neon
uv run pytest -m integration tests/integration/test_ensemble.py -s
```

The cloud cases call the providers directly; the local model's go to the stack's Ollama, on
`localhost:11434`, as `test_generation.py`'s do.

Expected, for each allowed model of each provider and for `gpt-oss:20b`, as the synthesizer:
- **Two agreeing answers**: a synthesis citing the passages that hold them.
- **An answer with a claim the passages lack**, the invented name: absent from the synthesis.
- **An abstention beside a supported answer**: an answer, not an abstention.
- **The Portuguese case**: in Portuguese.
- **Two summaries**: the type's sections, no citation.
- **Two summaries that give different years for one event, without the chapter**: neither year.
- **In every case**:
  - each citation resolving to a passage given;
  - no phrase of the cases' list of mentions: "Answer A", "both answers", "the drafts", and their
    Portuguese;
  - no synthesis stopped at its token limit.

Then, end to end through the default panel, one question and one summary, every outcome as
expected. When a provider allows two models, the case that runs them as two members at once
passes (research.md R3). The output prints each synthesis prompt's estimate beside the provider's
count.

**When a case fails**, the wording of `contracts/prompts.md` changes, the cases run again on every
model, and `docs/decisions.md` records the reply that made it change. **When the two-members case
fails**, research.md R3's fallback applies: a client for each member.

Close the shell afterwards: it holds the keys.

## 3. The change, into the running stack

Before the change, save what `main` prints, outside the repository:

```bash
mkdir -p ~/ensemble-checks
docker compose exec app book-rag doctor > ~/ensemble-checks/doctor-main.txt
```

Then put the branch's code into the running container, which keeps its library, and restart the
app. No dependency changes, so nothing is installed:

```bash
tar -c app | docker compose exec -T -u root app tar -x --overwrite -C /app
docker compose restart app
docker compose exec app book-rag list-books
```

Expected: `book_001`, indexed, as before.

## 4. The flag off (SC-001)

```bash
docker compose exec app book-rag doctor | diff ~/ensemble-checks/doctor-main.txt - && echo same
docker compose exec app book-rag ask "O que foi a revolução industrial?" --book book_001 --ensemble
```

Expected:
- `doctor` prints `same`: no `ensemble` row.
- The `ask` refusal: `error: The ensemble isn't enabled: …`.
- In the browser, the Chat and Summarization tabs show no Ensemble option, no panel and no
  synthesizer.
- A question and a summary with the local model, and with a cloud model and its fallbacks, look
  and work as before.

## 5. The commands, with the settings passed to each (SC-002, SC-006, SC-008, User Stories 1 to 3)

The container's environment doesn't hold the ensemble's settings yet, so each command gets them for
itself alone:

```bash
E=(-e ENSEMBLE_ENABLED=true -e ENSEMBLE_MEMBERS=claude-opus-5-5,gpt-6.2-sol -e ENSEMBLE_SYNTHESIZER=gemini-4-neon)
docker compose exec "${E[@]}" app book-rag doctor
docker compose exec "${E[@]}" app book-rag ask "O que foi a revolução industrial?" --book book_001 --chapter 9 --ensemble
docker compose exec "${E[@]}" app book-rag ask "Qual era o nome do cachorro do autor?" --book book_001 --chapter 9 --ensemble
```

**`doctor`** shows the `ensemble` row of `contracts/configuration.md`.

**The first question.**
- Standard error: the notice, then a line as each member ends, Sol first, then that Neon writes
  the final answer.
- Standard output: the synthesis in Portuguese, its sources resolving to chapter 9's passages, the
  closing `Synthesized by gemini-4-neon (Google) from 2 answers`.
- Then both members' answers, under their letters.

**The second question** asks what no passage holds. When both members abstain, the answer is the
panel's sentence in the question's language, `Nenhum membro do painel encontrou a resposta nos
trechos.`, and nothing was sent to Google: the log's `question answered by ensemble` event reads
`all abstained`. When one answers anyway, its answer is
the one to read: the synthesis follows the passages.

**A summary, saved, then regenerated:**

```bash
docker compose exec "${E[@]}" app book-rag summarize book_001 9 --ensemble --save
docker compose exec app book-rag reindex-all --regenerate-summaries
```

- The summary's progress names each member's steps. Its report line, on standard error, names the
  synthesizer, the summaries it read and whether the chapter's text went with them, and its tokens.
  Each member's summary follows the final one on standard output, under its header, with its own
  line of steps, time and tokens (contracts/interface.md, `summarize --ensemble`).
- Its JSON file holds the `ensemble` record of `contracts/records.md`.
- `reindex-all` lists it as kept, with its models, and calls no model for it.
- `md5sum` of its two files is the same before and after.

**Another panel, then each refusal:**

```bash
docker compose exec "${E[@]}" app book-rag ask "O que foi a revolução industrial?" --book book_001 --ensemble --member gpt-oss:20b --member gpt-6.2-sol --synthesizer claude-opus-5-5
docker compose exec "${E[@]}" app book-rag ask "…" --ensemble --member gpt-6.2-sol
docker compose exec "${E[@]}" app book-rag ask "…" --ensemble --member gpt-6.2-sol --member gpt-6.2-sol
docker compose exec "${E[@]}" app book-rag ask "…" --ensemble --synthesizer gpt-6.2-sol
docker compose exec "${E[@]}" app book-rag ask "…" --ensemble --member claude-opus-5.5 --member gpt-6.2-sol
docker compose exec "${E[@]}" app book-rag ask "…" --member gpt-6.2-sol
```

- The first: the notice says `gpt-oss:20b, locally`, and "If every member fails, the request ends
  with an error"; Opus writes the final answer.
- The next four: each refused before anything is searched or sent, with the models offered
  (`contracts/services.md`).
- The last: refused by the service, status 1, before anything is searched or sent: a panel belongs
  to the ensemble.

**The startup refusals.** Each command builds the app's container from its own environment, and
stops:

```bash
docker compose exec -e ENSEMBLE_ENABLED=maybe app book-rag doctor
docker compose exec -e ENSEMBLE_ENABLED=true -e ENSEMBLE_MEMBERS=gpt-6.2-sol -e ENSEMBLE_SYNTHESIZER=gemini-4-neon app book-rag doctor
docker compose exec -e ENSEMBLE_ENABLED=true -e ENSEMBLE_MEMBERS=claude-opus-5-5,gpt-6.2-sol -e ENSEMBLE_SYNTHESIZER=gpt-6.2-sol app book-rag doctor
```

Expected: each message of `contracts/configuration.md`, status 1, and the app's server untouched.

## 6. The tabs, after `make up` (User Stories 1 to 3, FR-006 to FR-009, FR-015, FR-016, FR-026)

The tabs see the settings only in the app's own environment, which takes recreating the container.
**This deletes the library, `book_001` included** (§ 0). Save its original first, out of the
repository, then add the three settings to `.env`:

```bash
docker compose cp app:/app/data/original_books/book_001/original.md ~/a-era-das-revolucoes.md
printf '%s\n' ENSEMBLE_ENABLED=true ENSEMBLE_MEMBERS=claude-opus-5-5,gpt-6.2-sol ENSEMBLE_SYNTHESIZER=gemini-4-neon >> .env
make up
docker compose exec app book-rag reset-everything --confirm "DELETE EVERYTHING"
docker compose cp ~/a-era-das-revolucoes.md app:/tmp/a-era-das-revolucoes.md
docker compose exec app book-rag add-book /tmp/a-era-das-revolucoes.md
docker compose exec app book-rag list-books
```

Expected: the book back, indexed, as `book_001`. Then, in the browser:

**Chat.**
- The choice ends with `Ensemble`; the local model is preselected.
- Picking Ensemble hides the fallbacks, shows the panel and the synthesizer filled with the
  defaults, and the notice of `contracts/interface.md`.
- Ask about chapter 9: the status names both members; under "Download the answer", an accordion
  for each, closed, titled `claude-opus-5-5 · Anthropic: writing…` and
  `gpt-6.2-sol · OpenAI: writing…`, Sol's title turning to `answered in …` first; then Neon's
  synthesis streams into the main box, the only one open; then the final status and sources. Open
  an accordion: the member's answer, its sources, time and tokens. Nothing scores or ranks them.
- "Download the answer" saves `answer_<the question's words>.md`, whose note names Neon and both
  members; each member's "Download this answer" saves the same name ending with its model, whose
  note names that model.
- Add `gpt-oss:20b` to the panel: the notice follows. Ask again: three accordions, the local one
  streaming too.
- Load the page again: the local model, and the defaults.

**Research.** After an ensemble answer:
- the LLM row names `gemini-4-neon (Google), from the panel's answers`;
- a row for each member;
- the synthesis prompt as the final context, with "Answer A" and "Answer B" and no model's name;
- the members' prompt, one for both, which is what each member's provider received (SC-002);
- Neon's reasoning summary, or "None came back".

While the members work, each accordion reads `Writing…` until its first words: Opus's for longer,
as it reasons first.

**Summarization.**
- Ensemble picked in this tab only: the Chat tab keeps its own choice.
- The notice, then a summary of chapter 9: progress per member, the report of
  `contracts/interface.md`, and under "Download the summary" an accordion for each member, closed,
  titled with its model and `summarized in …`, holding its report line and its whole summary.
- Download it: the file's note names Neon and both members. Each member's "Download this summary"
  saves `<book>_chapter_09_<type>_<model>.md`, whose note names that model.

## 7. A member that fails, and a synthesizer that fails (SC-007, FR-022 to FR-025)

A name that Anthropic doesn't know, allowed for these two commands only, makes a model fail on
purpose:

```bash
X=(-e ANTHROPIC_MODELS=claude-opus-5-5,claude-no-such-model)
docker compose exec "${X[@]}" app book-rag ask "O que foi a revolução industrial?" --book book_001 --ensemble --member gpt-6.2-sol --member claude-no-such-model
docker compose exec "${X[@]}" app book-rag ask "O que foi a revolução industrial?" --book book_001 --ensemble --member gpt-6.2-sol --member claude-opus-5-5 --synthesizer claude-no-such-model
```

- **The first**: `claude-no-such-model` fails as a member, said with its reason; Sol's answer alone
  feeds Neon's synthesis.
- **The second**: both members answer, the synthesizer fails, and `ask` prints both members'
  answers, says that no final answer was written, and exits with status 1.

In the tab, a failing member and its withdrawn text are the unit tests' to show (SC-007, SC-012):
allowing an unknown name there would take another `make up`.

## 8. The key and the text, nowhere (SC-011)

```bash
docker compose exec app sh -c 'for k in "$ANTHROPIC_API_KEY" "$OPENAI_API_KEY" "$GEMINI_API_KEY"; do [ -n "$k" ] && grep -rlF "$k" logs data; done; echo checked'
docker compose exec app sh -c 'grep -rlF "O que foi a revolução industrial" logs || echo "no question in the logs"'
```

Expected: only `checked`, and "no question in the logs". The logs searched are those since § 6's
`make up`, which deleted the earlier ones; §§ 5 and 7's commands ran before or after it, and the
ones after it are enough.

## 9. The measurement (SC-010, User Story 4, FR-030 to FR-032)

As the README's Benchmarks section restores the benchmark, with this feature's two experiments
beside the others:

```bash
git archive c7bb785 benchmarks/experiments | tar -x
rm benchmarks/experiments/extraction.yaml
cp -r specs/005-markdown-only/benchmarks/. benchmarks/
cp -r specs/013-llm-ensemble/benchmarks/. benchmarks/
# the three Markdown books go into benchmarks/books
docker compose cp -a benchmarks app:/app/
docker compose exec app book-rag pull-models --all
docker compose exec app book-rag validate-benchmark
```

**A cloud name refused first.** Make a copy of `ensemble_generation.yaml` whose panel names
`claude-opus-5-5`, and run it: refused before the run, with no request to any provider.

**A sample, then the whole of both experiments:**

```bash
C="$(git describe --always --dirty)"
docker compose exec app book-rag benchmark benchmarks/experiments/ensemble_generation.yaml --limit 1 --commit "$C"
docker compose exec app book-rag benchmark benchmarks/experiments/ensemble_generation.yaml --commit "$C"
docker compose exec app book-rag benchmark benchmarks/experiments/ensemble_summarization.yaml --commit "$C"
docker compose exec app book-rag benchmark-report benchmarks/results/<run> --baseline gpt_oss_20b
docker compose cp app:/app/benchmarks/results benchmarks/
```

Expected:
- **Each result** records every model's digest, and each ensemble row holds both members' answers
  or summaries beside the final one, with the letters' order.
- **The report** compares the ensemble with each model alone, an interval per metric.
- **Read the rows before concluding**: what the synthesis kept, dropped or added, the right answers
  it lost that a member had, and its length beside the members'.
- **Apply FR-032's rule**, fixed before the run. The README says that the ensemble answers or
  summarizes better than `gpt_oss_20b` only if at least one of the kind's metrics is better, by an
  interval that excludes zero, and none is worse. Otherwise it names what moved, and claims nothing.
  The tokens beside each difference say what it cost.
- **Record the run and its reading in `docs/benchmark-results.md`**, whatever it shows.

## 10. The records

`README.md`, `docs/decisions.md` and `docs/benchmark-results.md` say what research.md R14 lists.
Then `make lint-check` and `make test` once more.

# Quickstart: checking Google's Gemini models for chat and summaries

How to check, on the owner's machine, that the feature does what the spec asks. The contracts say
what each check expects in detail: `contracts/configuration.md` and `contracts/providers.md`. The
interfaces' wording is 008's (`specs/008-cloud-llm-providers/contracts/interface.md`).

## 0. Before anything

- **A Gemini API key**, from Google AI Studio, in a project with billing enabled
  (Clarifications), in `.env` as `GEMINI_API_KEY`, never in a chat or a file of the repository.
  `GEMINI_MODELS=gemini-4-neon` beside it, the owner's choice (spec, Clarifications, Session
  2026-11-30). The project pays from prepaid credit, which a request fails without. The checks
  below spend well under a dollar, most of it in § 2 and § 7.
- **A name that Google doesn't know**, `gemini-no-such-model`, to make a model fail on purpose,
  and Claude's and OpenAI's settings as they are in `.env`, for the mixed sequences.
- **The library is kept through § 8**: §§ 1 and 2 don't touch the stack, and § 3 puts the change
  into the running container, which keeps `book_001`, *A Era das Revoluções*. **§ 9 recreates the
  app container, which deletes what it holds** (Principle II): the library, `book_001` and every
  summary saved from it, whichever model wrote it, the logs, the tokenizers and the reranker's
  weights it downloaded, and its copy of `benchmarks/`. ChromaDB and Ollama keep their data. § 9
  copies the book's original out first.

## 1. Unit tests and lint (SC-013, SC-008, SC-009, SC-012)

```bash
make lint-check
make test
```

Expected: clean, and every test passes, `tests/unit/test_gemini_provider.py` included. Then:

```bash
git diff main --stat -- app/services app/interface app/main.py app/config app/generation/base.py \
  app/generation/cloud.py app/generation/factory.py \
  tests/unit/test_anthropic_provider.py tests/unit/test_openai_provider.py
```

Expected: no output. The services, the tabs, the commands and the shared generation code are as on
`main` (SC-012, research.md R5), and the other providers' tests passed without a change (SC-013).

Then the libraries that read Google's key variables (FR-017, research.md R8):

```bash
grep -rlE "GEMINI_API_KEY|GOOGLE_API_KEY" .venv/lib/python3.13/site-packages --include=*.py \
  | sed 's|.venv/lib/python3.13/site-packages/||' | cut -d/ -f1 | sort -u
```

Expected: `chromadb`, `google` (Google's own SDK), `instructor`, `langchain_community` and `ragas`
(a string in its command line's help), and nothing else. A new name is read before going on, and
joins the list in the spec and `docs/decisions.md`, or is kept from the key.

## 2. The real models, before the stack (SC-003, SC-010, FR-025, Principle V)

On the host, with the settings exported from `.env` into this shell only:

```bash
set -a; . ./.env; set +a
uv run pytest -m integration tests/integration/test_cloud_generation.py -s
```

The cloud tests need no running stack: they call the providers directly.

Expected:
- **Each allowed model, Gemini 4 Neon alone,** passes the key check, the five answerable cases with citations that
  resolve, the three unanswerable ones read as abstentions, and the short summary cited by lookup.
  Claude's and OpenAI's models run too, on their settings, and pass as before.
- **The output prints**, per model: the app's estimate and Google's input tokens for the eight
  questions' prompts and the summary's, and the largest ratio (SC-010); each reply's
  `total_input_tokens`, `total_output_tokens`, `total_thought_tokens` and `total_tokens`, to
  settle whether the output already counts the thinking, and that the completion counts it once
  (research.md R3); each reply's final status, and whether one cut by its limit came as
  `incomplete`; and each model's `supported_actions`, `thinking` and input limit from the check
  (research.md R9).
- **A recitation stop**, if one comes, fails that case with "it declined the request (its reply
  repeated its source too closely)", and is noted with where Google sent it: an `error` event, the
  interaction's errors, or a step's error (research.md R3).

Then, by research.md R6's rules, in this order, running the cases again after each change:
- **A model the project can't use**, because Google doesn't know it for the key or won't serve it
  to the project: drop it from `GEMINI_MODELS` in `.env`, and record it with Google's code for
  `docs/decisions.md` (SC-003). The feature holds while one model remains.
- **An abstention in words, without the marker**, on any case of any model: set
  `check_abstentions: true` in `cloud_profiles.gemini`, for every model.
- **A reply that ran out during its thinking** (incomplete, no text): double `reasoning_tokens`.
- **A completion count that holds the thought tokens twice**: correct the sum in the provider
  (research.md R3).
- **The largest ratio**: into the profile's comments; above 1.11, the README says what the window
  caps in Google's tokens.

Close the shell afterwards: it holds the key, as FR-004 allows.

## 3. The change, into the running stack

The app container keeps its library while its environment and code are brought to the branch. As
root in the container, install the SDK at the version `uv.lock` holds, copy `app/` and `config/`
in, and restart the app:

```bash
V=$(uv tree --package google-genai --depth 0 | awk '/google-genai/ {print $2}' | tr -d v)
docker compose exec -u root app uv pip install --python /app/.venv/bin/python "google-genai==$V"
tar -c app config | docker compose exec -T -u root app tar -x --overwrite -C /app
docker compose restart app
docker compose exec app book-rag list-books
```

Expected: `book_001`, indexed, as before. The container now differs from its image until § 9's
`make up` rebuilds it from `uv.lock`. Gemini's settings aren't in the container's environment yet,
so each command below passes them, and only that command sees them:

```bash
G=(-e GEMINI_API_KEY="$(grep ^GEMINI_API_KEY= .env | cut -d= -f2- | tr -d '"')"
   -e GEMINI_MODELS="$(grep ^GEMINI_MODELS= .env | cut -d= -f2- | tr -d '"' | cut -d' ' -f1)")
```

## 4. The checks (SC-002, FR-002, FR-018)

```bash
docker compose exec "${G[@]}" app book-rag doctor
```

Expected: Claude's and OpenAI's rows as before, then `gemini gemini-4-neon`, found, with its
display name and input limit. Then:

```bash
docker compose exec -e GEMINI_API_KEY=wrong-key -e GEMINI_MODELS=gemini-4-neon app book-rag doctor
docker compose exec -e GEMINI_API_KEY=wrong-key app book-rag doctor
docker compose exec "${G[@]}" -e GEMINI_MODELS=gemini-4-neon,gemini-no-such-model app book-rag doctor
docker compose exec app book-rag doctor
```

Expected: one failing row, "Google refused the API key", and the other providers' rows unchanged;
a failing row naming the missing `GEMINI_MODELS`; `gemini-no-such-model` failing, `gemini-4-neon`
found; and, without the settings, `doctor` as on `main`. A 403, if the project gets one, fails
each model's row with Google's code, and the check goes on. The status and code that Google sent for
the wrong key go to `docs/decisions.md` (research.md R4). That startup and local answers make no
request to Google is shown by the unit tests (SC-002), not here.

## 5. Questions (SC-005, User Story 1)

```bash
Q="O que o autor chama de dupla revolução?"
docker compose exec "${G[@]}" app book-rag ask "$Q" --book book_001 --language Portuguese
docker compose exec "${G[@]}" app book-rag ask "$Q" --book book_001 --language Portuguese --model gemini-4-neon
docker compose exec "${G[@]}" app book-rag ask "Quem venceu a Copa do Mundo de 1998?" --book book_001 --model gemini-4-neon
```

Expected: the notice on standard error before anything is sent, naming Google; the same sources, in
the same order, for the two answers; every citation resolving; the answers in Portuguese; the
last one an abstention. The inference log's `generation finished` names the model Google reported.
A recitation, if one comes, is said as such and answered by the local model; § 7 counts them.

## 6. Fallbacks across providers (SC-007, User Story 3)

```bash
docker compose exec "${G[@]}" -e GEMINI_MODELS=gemini-4-neon,gemini-no-such-model app book-rag ask "$Q" --book book_001 --model gemini-no-such-model --fallback claude-haiku-5-5
docker compose exec "${G[@]}" -e ANTHROPIC_MODELS=claude-haiku-5-5,claude-no-such-model app book-rag ask "$Q" --book book_001 --model claude-no-such-model --fallback gemini-4-neon
docker compose exec "${G[@]}" -e GEMINI_MODELS=gemini-no-such-model -e ANTHROPIC_MODELS=claude-no-such-model -e OPENAI_MODELS=gpt-no-such-model app book-rag ask "$Q" --book book_001 --model gemini-no-such-model --fallback claude-no-such-model --fallback gpt-no-such-model
```

Expected: Claude Haiku answers after the Google failure; `gemini-4-neon` answers after the Claude
failure, and the local model makes no generation; `gpt-oss:20b` answers after three failures,
listed in order, each with its provider. Each notice names the providers in the sequence's order.

## 7. Recitation on the real book (SC-004), and summaries (SC-006, User Story 2)

For each allowed model, Gemini 4 Neon alone, three questions and one chapter of `book_001`,
unsaved. The chapter is the app's chapter 9, the book's "Capítulo 2: A revolução industrial", 62
chunks of the book's own prose, on one question's subject; the app's chapter 2 is the title page:

```bash
for M in gemini-4-neon; do
  for QQ in "O que o autor chama de dupla revolução?" \
            "Por que a Revolução Industrial começou na Grã-Bretanha?" \
            "Como o autor descreve a situação dos camponeses na Europa por volta de 1789?"; do
    docker compose exec "${G[@]}" app book-rag ask "$QQ" --book book_001 --language Portuguese --model "$M"
  done
  docker compose exec "${G[@]}" app book-rag summarize book_001 9 --language Portuguese --model "$M"
done 2>&1 | tee /tmp/gemini-recitation.log
grep "repeated its source too closely" /tmp/gemini-recitation.log | grep -o "gemini-4-[a-z]*" | sort | uniq -c
rm /tmp/gemini-recitation.log
```

Expected: each request answered by the Gemini model, or, after a recitation, by the local model,
with the recitation said. The count, per model and per kind of request, goes to
`docs/decisions.md`, as an indication on four requests, not a rate (FR-024, SC-004). When more
than one of the four stop for recitation, or the summary does, the owner hears of it, with the
counts, before the pull request opens, and decides whether Gemini stays offered as it is. The
log holds the book's text, so it lives in `/tmp`, outside the repository, and is deleted once
counted (spec, Assumptions).

A saved Gemini summary, its record and `reindex-all --regenerate-summaries` leaving it byte for
byte are shown by the unit tests (SC-006): on the stack, `reindex-all` would rebuild the owner's
library, so it doesn't run here.

## 8. The key, nowhere (SC-011)

```bash
docker compose exec "${G[@]}" app sh -c 'grep -rlF "$GEMINI_API_KEY" logs data || echo "no trace of the key"'
```

Expected: "no trace of the key", after §§ 4 to 7, the wrong key and the failures included.

## 9. The tabs, after `make up` (FR-007, User Stories 1, 3 and 4)

The settings reach the interface only in the app's own environment, which takes recreating the
container. **This deletes the library, `book_001` included** (§ 0). Save its original first, out
of the repository:

```bash
docker compose cp app:/app/data/original_books/book_001/original.md ~/a-era-das-revolucoes.md
make up
docker compose exec app book-rag reset-everything --confirm "DELETE EVERYTHING"
docker compose cp ~/a-era-das-revolucoes.md app:/tmp/a-era-das-revolucoes.md
docker compose exec app book-rag add-book /tmp/a-era-das-revolucoes.md
docker compose exec app book-rag list-books
```

`reset-everything` clears the collections that ChromaDB kept, as in 008 and 009. Expected: the book
back, indexed, as `book_001`. Then, in the browser:
- **Chat**: the choice lists `gpt-oss:20b (local)`, Claude's models, OpenAI's, then
  `gemini-4-neon (Google)`. Picking `gemini-4-neon` with
  `claude-sonnet-5-5` as its fallback shows "…go to Google: gemini-4-neon, then Anthropic:
  claude-sonnet-5-5. If they fail, gpt-oss:20b answers, locally." Ask with `gemini-4-neon`: the
  answer streams.
- **Research**: after that answer, "gemini-4-neon (Google)", the tokens read and generated, the
  time to first token and the total, loading and prompt processing unavailable, and the reasoning
  under "A summary of the reasoning, as Google returns it", or "None came back." "Check again"
  shows Google's rows; the checks that run on their own after an answer don't.
- **Summarization**: the notice for `gemini-4-neon` names Google and the chapter's text; a summary
  saved and downloaded names `gemini-4-neon` and Google in its note.

## 10. Benchmarks stay local, and the whole suite (SC-009, FR-020, Principle V)

As 008's § 12, with `gemini-4-neon` in the variant's `llm.model`, then as the judge's `model`.
Expected: both refused before the run starts, and no request reaches Google.

On the host, with the stack up from § 9 and the settings exported:

```bash
set -a; . ./.env; set +a
make test-integration
```

Expected: the cloud cases pass on every model that stays in the three providers' lists, and the
local and stack tests pass as on `main`. If the reranker's GPU test runs out of memory while
`gpt-oss` is loaded, as it did in 008 and 009, unload the model and run that test again. Close the
shell afterwards.

## 11. The records

`README.md` and `docs/decisions.md` say what FR-023 and FR-024 ask, with the measurements of §§ 2,
4 and 7.

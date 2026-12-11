# Quickstart: checking that the tabs open on the ensemble

Run from the repository root, on `feat/ensemble-default`. Section 1 touches nothing that runs.
Section 2 copies the branch's code into the app container and restarts it, which keeps the
library. Section 3 recreates the app container, **which empties the library**.

## 1. Unit tests and lint

```bash
make lint-check
make test
```

Expected: both pass. The new tests are listed in research.md R7.

## 2. The startup refusals and `doctor`, without recreating anything

The running app container gets the branch's code, keeps its library, and each command takes its
settings for itself alone (`specs/013` research.md R15):

```bash
tar -c app | docker compose exec -T -u root app tar -x --overwrite -C /app
docker compose restart app
docker compose exec -e ENSEMBLE_ENABLED=false -e ENSEMBLE_DEFAULT=true app book-rag doctor   # refusal B
docker compose exec -e ENSEMBLE_DEFAULT=yes app book-rag doctor                             # refusal A
docker compose exec -e ENSEMBLE_DEFAULT=true app book-rag doctor                            # row says the tabs open on it
docker compose exec -e ENSEMBLE_DEFAULT=true app book-rag ask "Who is the narrator?" --book <id>   # the local model answers
```

Expected: the two refusals word for word as
[contracts/configuration.md](contracts/configuration.md) gives them, and the app doesn't start. The
`ensemble` row ends with `; the Chat and Summarization tabs open on it`. The `ask` report names the
local model. The third and fourth commands assume the running container already has
`ENSEMBLE_ENABLED=true` and a valid panel, which the owner's `.env` gives it.

## 3. The tabs, after `make up`

**`make up` recreates the app container and deletes the library**: the books, their index and
their summaries (Principle II). First, copy each original out:

```bash
docker compose exec app book-rag list-books
docker compose cp app:/app/data/original_books ~/ensemble-default-originals   # book_NNN/original.md each
```

Set the owner's `.env` as [contracts/configuration.md](contracts/configuration.md) gives it, editing
only those lines, then:

```bash
make up
```

Add the books back from `~/ensemble-default-originals` (README, Library), then open the app and
check:

1. **Chat tab**: Model shows Ensemble. Panel: `gemini-4-neon`, `gpt-6.2-sol`, `claude-opus-5-5`.
   Synthesizer: `claude-fable-5-2`, offering `claude-fable-5-2`, `gpt-6.2-astra`,
   `gemini-4-carbon` and the local model. No fallbacks. The notice names the three members, then
   `claude-fable-5-2`. Ask a question: the panel's three answers and the final one appear.
2. **Summarization tab**: the same, the notice worded for a chapter, and Summary type
   `comprehensive`. Generate a summary: the ensemble writes it.
3. **Reload** after picking the local model in the Chat tab: both tabs open on Ensemble again.
4. **The API stays local**:
   `uv run python -c "from gradio_client import Client; print(Client('http://127.0.0.1:7860').view_api(return_format='dict', print_info=False)['named_endpoints']['/ask']['parameters'][4])"`
   shows `'parameter_default': 'gpt-oss:20b'` (adjust the port to `GRADIO_BIND_ADDRESS`'s).

## 4. Integration tests

```bash
make test-integration
```

Expected: they pass. The new test checks the endpoints' Model default against the running app.

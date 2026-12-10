# Quickstart: validating one local LLM

The checks that show the feature works, in the order they run. Each names the success criterion
or scenario it proves. Commands run at the repository's root, on the branch, unless they say
otherwise.

## 1. Unit tests and lint (SC-003)

```bash
make lint-check
make test
```

Expected: both pass. No test names a removed model (§ 2). The benchmark's tests check the two
refusals with made-up names: a variant whose model has no profile, and a variant that sets
`ensemble` (research R8).

## 2. The search (SC-001)

```bash
git grep -n -i -E 'gemma|qwen3\.5|qwen3_5|qwen3:14b|qwen3_14b|qwen3-14b' -- . ':!specs' ':!.specify'
git grep -n -E 'default_llm|abstention_cases' -- . ':!specs' ':!.specify'
git grep -n -E 'EnsembleVariant|_check_variants|_model_settings|_run_ensemble_|_FinalSummary|_panel_answer|_member_reply_row|_member_summary_row|ensemble_order|ensemble_experiment|answering_calls|summarization_with|synthesis_seconds' -- . ':!specs' ':!.specify'
```

Expected:
- **The first** finds lines only in `docs/decisions.md`, all in the section "Removed: gemma4
  and the qwen LLMs (v0.14.0)".
- **The second** finds lines in the same section, and the restore steps' line
  `rm benchmarks/experiments/default_llm_*.yaml`, once in `README.md` and once in
  `docs/benchmark-results.md`.
- **The third** finds nothing.
- **What has no name**: reading `git diff main...HEAD -- app/evaluation/benchmark.py` against
  research R6's table shows the ensemble-only branch, property and imports gone. § 1's
  `make lint-check` fails on an import left unused.

`contracts/records.md` gives the table.

## 3. The same as `main` (SC-002, SC-006)

A throwaway script in the session's scratchpad, as research R14 describes it, prints one SHA-256
per prompt and the fingerprint's inputs. It runs on both trees with the same `.venv`:

```bash
repo=$(pwd) scratch=<the session's scratchpad>
git worktree add "$scratch/main-tree" "$(git merge-base main HEAD)"
(cd "$scratch/main-tree" && PYTHONPATH=. "$repo/.venv/bin/python" <script>) > "$scratch/main.txt"
PYTHONPATH=. .venv/bin/python <script> > "$scratch/branch.txt"
diff <(tail -n +2 "$scratch/main.txt") <(tail -n +2 "$scratch/branch.txt") && echo identical
git worktree remove "$scratch/main-tree"
```

The first line of each output is the tree's path, which differs by design, so the comparison
starts at the second.

`PYTHONPATH=.` makes the script import `app` from the tree it runs in, ahead of the `.venv`'s
copy, and it reads that tree's `config/`. So each tree's code builds its own prompts.

Expected: `identical`. Then:

```bash
git diff main...HEAD --name-only
git diff main...HEAD -- app/generation/prompts.py config/models.yaml
```

Expected:
- **The file list** has only:
  - the files of `plan.md`'s Project Structure;
  - the records and this spec's folder;
  - the constitution, whose diff is its amendment: the pointer, the version and the date.
- **`prompts.py`** changes only comment lines.
- **`models.yaml`** loses the three profiles and rewords the Gemini profile's comment, and nothing
  else.

The results are recorded in the spec, under "Results of the implementation": the number of
prompts compared, whether every hash matched, and whether the fingerprint's inputs matched.

## 4. The host's experiments (FR-011, FR-012)

```bash
ls benchmarks/experiments
grep -h -A2 '^  - name:' benchmarks/experiments/{generation,summarization,performance}.yaml
diff -r benchmarks/experiments/generation.yaml specs/014-one-local-llm/benchmarks/experiments/generation.yaml
ls benchmarks/results | wc -l
```

Expected:
- **No `default_llm_*.yaml`** among the experiments.
- **The variants**: only `gpt_oss_20b`, `gpt_oss_20b_8k` and `gpt_oss_20b_16k`.
- **The record** matches the host's file, and likewise for the other two.
- **The results**: 16 entries, as before: the 15 result folders and `compare_originals_markdown.md`.

## 5. The stack (SC-004)

The stack has no containers. `make up` builds this branch's image and creates every container.
The library, the vectors and the models then start empty, since none is in a volume
(Principle II). `make down` at the end removes the containers, and everything they hold with them.

```bash
make up
./scripts/pull_models.sh --all
docker compose exec ollama ollama list
docker compose cp benchmarks/books/on-liberty.md app:/tmp/
docker compose exec app book-rag add-book /tmp/on-liberty.md
docker compose exec app book-rag list-books
docker compose exec app book-rag ask "What does Mill say about the tyranny of the majority?"
docker compose exec app book-rag summarize <book-id> 1 --save
```

Expected:
- **`pull-models --all`** prints `gpt-oss:20b`, `qwen3-embedding:0.6b` and `bge-m3`, and no other
  LLM.
- **`ollama list`** gives the sizes the README's comment states (research R11).
- **The answer** comes with citations that resolve to *On Liberty*'s chapters.
- **The summary** is saved, with its references.

## 6. The refusals (SC-005)

The runner reads the dataset and checks the books before it reads a variant, so the host's
`benchmarks/` goes into the container first, as the README's Benchmarks section does:

```bash
docker compose exec app sh -c 'cp -r config /tmp/c && sed -i "0,/model: gpt-oss:20b/s//model: gemma4:12b/" /tmp/c/models.yaml && CONFIG_DIR=/tmp/c book-rag doctor'

docker compose cp -a benchmarks app:/app/
docker compose exec app sh -c 'ls benchmarks; ls benchmarks/results | wc -l'
docker compose exec -T app sh -c 'cat > benchmarks/experiments/removed.yaml' <<'EOF'
name: removed
kind: generation
description: A variant for a removed model.
judge: {model: gpt-oss:20b, embedding_model: qwen3-embedding:0.6b, max_tokens: 6000}
variants:
  - name: qwen3_5_9b
    overrides:
      llm: {model: "qwen3.5:9b"}
EOF
docker compose exec app book-rag benchmark benchmarks/experiments/removed.yaml

docker compose cp specs/013-llm-ensemble/benchmarks/experiments/ensemble_generation.yaml app:/app/benchmarks/experiments/
docker compose exec app book-rag benchmark benchmarks/experiments/ensemble_generation.yaml
docker compose exec app sh -c 'ls benchmarks; ls benchmarks/results | wc -l'
```

Expected:
- **`doctor`** stops with `error: Invalid configuration in /tmp/c: … llm_profiles has no entry
  for llm.model 'gemma4:12b'`.
- **The `qwen3.5:9b` experiment** ends with `llm_profiles has no entry for llm.model
  'qwen3.5:9b'`, as the last line of a traceback, as on `main` (research R8).
- **The ensemble experiment** stops with `error: Invalid experiment …: … variants.<n>.ensemble
  Extra inputs are not permitted`.
- **`benchmarks`** still has no `workspace`, and `results` the same 16 entries as before: none of
  the three made a folder, opened a workspace or called a model.

The two experiment files are deleted from the container afterwards.

## 7. Restoring the experiments (US3, scenario 6)

The README's steps run in an empty folder. Then every experiment they restore is checked for
acceptance: its file loads, and every variant's configuration validates with its overrides,
which is where a model without a profile is refused (`contracts/benchmark.md`):

```bash
repo=$(pwd) dir=$(mktemp -d)
(cd "$dir" && git -C "$repo" archive c7bb785 benchmarks/experiments | tar -x \
  && rm benchmarks/experiments/extraction.yaml benchmarks/experiments/default_llm_*.yaml \
  && for s in 005-markdown-only 007-retrieval-rows 014-one-local-llm; do cp -r "$repo/specs/$s/benchmarks/." benchmarks/; done)
uv run python -c 'import sys, pathlib
from app.config.loader import load_settings
from app.evaluation.benchmark import apply_overrides, load_experiment
settings = load_settings(pathlib.Path("config"))
for p in sorted(pathlib.Path(sys.argv[1]).glob("*.yaml")):
    variants = load_experiment(p).variants
    for v in variants: apply_overrides(settings, v.overrides)
    print(p.name, [v.name for v in variants])' "$dir/benchmarks/experiments"
```

Expected: seven experiments, every one accepted: `generation`, `historical_spelling`,
`markdown_books`, `no_reranking`, `performance`, `retrieval`, `summarization`. No variant names a
removed model. The README's and `docs/benchmark-results.md`'s steps are these, word for word.

The same check on the host's `benchmarks/experiments/` accepts every file there (US3, scenario
1).

## 8. Integration tests and `doctor` (SC-003)

With the stack up and the models pulled (§ 5):

```bash
make test-integration
make doctor
```

Expected:
- **`make test-integration`** passes on `gpt-oss:20b`, `qwen3-embedding:0.6b` and
  `Qwen3-Reranker-0.6B`, without the reply check's proof. The cloud tests run with their keys
  in `.env`, and are skipped without them.
- **`doctor`** reports no failure.

## 9. The records (FR-014 to FR-018)

Read, against `contracts/records.md`:
- **`README.md`**: Answers, Summaries, Cloud models, Ensembles and Benchmarks.
- **`docs/decisions.md`**: the reworded entries, and the new "Removed" section.
- **`docs/benchmark-results.md`**: the opening, and the five reworded sections after it.
- **The constitution**: version 3.1.1, naming `specs/014-one-local-llm/benchmarks/`, amended by
  the owner before the pull request opens.
- **Passages that describe the removed models without naming them**, which § 2's search can't
  find: a count of LLMs, the size `pull-models --all` downloads, "the candidates", "the default
  LLM's confirmation". Each says what holds with one local LLM.

Right before the merge, check the latest tag. If it moved, correct both v0.14.0 and `v0.13.7` in
`docs/decisions.md` and `docs/benchmark-results.md`:

```bash
git fetch --tags && git tag --sort=-v:refname | head -1
```

Then `make down` removes the stack.

# Contract: Records

What an ensemble summary leaves behind: its saved record, what `reindex-all` does with it, and the
note of its download (FR-021, FR-028, FR-029; research.md R9). A single model's summary keeps
exactly today's record, listing and note (SC-001).

## The saved record

`summarize --ensemble --save` writes the final summary's Markdown file as today, and its JSON file
with today's keys, taken from the final summary, plus `ensemble`:

```json
{
 "book_title": "02_a_era_das_revolucoes",
 "chapter_title": "Capítulo 2: A revolução industrial",
 "summary_type": "standard",
 "language": null,
 "model": "gemini-4-neon",
 "strategy": "synthesis",
 "statements": 31,
 "statements_without_source": 1,
 "chunks_total": 62,
 "chunks_covered": 62,
 "steps": 1,
 "incomplete_steps": 0,
 "verification": null,
 "provider": "gemini",
 "failed_attempts": [],
 "tokens": {"read": 31188, "generated": 3502},
 "ensemble": {
  "outcome": "synthesized",
  "synthesizer": {"model": "gemini-4-neon", "provider": "gemini", "read_chapter": true},
  "members": [
   {"letter": "B", "model": "claude-opus-5-5", "provider": "anthropic", "outcome": "answered",
    "steps": 1, "tokens": {"read": 31502, "generated": 2840}},
   {"letter": "A", "model": "gpt-6.2-sol", "provider": "openai", "outcome": "answered",
    "steps": 1, "tokens": {"read": 20811, "generated": 512}}
  ]
 }
}
```

- **The members** are listed in the panel's order. `letter` is the one each summary went to the
  synthesizer under, or `null` for a member that failed.
- **A member that failed** has `outcome: "failed"`, its `reason` and `detail`, the `step` that
  failed, and the tokens of the steps it finished, which were billed: as a failed attempt is
  recorded today (`specs/008` FR-022).
- **A cloud model's tokens** are recorded, and a local model's aren't, as today.
- **For `local alone`**, today's keys are the local model's summary, and `ensemble` records the
  synthesizer that wasn't called, with `read_chapter: false`, and every member's failure.
- **The members' summaries aren't saved** (FR-028). A summary without its synthesis isn't saved at
  all (FR-025).

## `reindex-all --regenerate-summaries`

`ChapterSummarizer.kept(metadata)` decides. A saved summary is kept, and no model is asked for it,
when its `provider` is a cloud provider, as today, or when its record's `ensemble.outcome` is
`synthesized`, whichever model the synthesizer was (FR-029). It is left byte for byte, and the
report lists it with its models:

```text
book_001, chapter_09_standard (synthesized by gemini-4-neon, Google, from claude-opus-5-5 and gpt-6.2-sol)
```

The report's caveat, that a kept summary's references may name sections that changed, covers these
as it covers a cloud summary. `ReindexReport.summaries_synthesized` says whether any summary kept
was a synthesis, so that the notice reads "written by a cloud model or synthesized by the ensemble"
from the report, never from the text of its lines (Principle IV).

**A summary that the local model wrote alone**, its outcome `local alone`, is written again with
the local model, as today's regeneration writes again a local summary whose cloud fallbacks failed
first. Its new record is a local summary's, without `ensemble`: the panel that failed belonged to
the request that wrote the old one.

## The download's note

The file is built as today: title, type line, the summary as the tab shows it, then a rule and a
closing note.

| Outcome       | Note                                                                                                                  |
| ------------- | --------------------------------------------------------------------------------------------------------------------- |
| `synthesized` | ``Synthesized by `gemini-4-neon`, a cloud model from Google, from summaries by `claude-opus-5-5` (Anthropic) and `gpt-6.2-sol` (OpenAI).`` |
| `local alone` | ``Written by `gpt-oss:20b`, a local model, after every member of the panel failed: `claude-opus-5-5` (Anthropic) and `gpt-6.2-sol` (OpenAI).`` |

**How a model is named.** The local model as the synthesizer is "a local model". A local member is
named `` `gpt-oss:20b` (local) ``. A member that failed under `synthesized` is left out: the note
names the summaries the synthesis drew on.

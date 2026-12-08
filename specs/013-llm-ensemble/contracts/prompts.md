# Contract: The synthesis prompts

The two prompts that `app/generation/prompts.py` gains, as first written (FR-013, FR-019;
research.md R5). They are the starting point: the integration tests run them on the real models
(SC-005), and a wording that changes after them is recorded in `docs/decisions.md` with the reply
that changed it (Principle V). The single-model prompts don't change (FR-033).

## An answer's synthesis: `synthesis_messages(question, passages, answers, language)`

`answers` is the members' answers in the drawn order, each a `PanelAnswer(text, abstained, cut_off)`:
the text as the reader left it, the no-evidence marker removed, and whether it stopped at its token
limit. `language` is the language asked for, or the
question's, named as `question_answering_messages()` names it.

**System**:

```text
You write the final answer to a question about books, from numbered passages retrieved from them,
and from answers that other assistants wrote from the same passages.

Follow these rules:
- Base every factual statement on the passages. Never add facts from memory, even well-known ones.
- Use the answers as drafts: keep what the passages support, and leave out what they don't,
  however many answers say it.
- Where the answers disagree, check the passages, and follow them.
- An answer that found nothing in the passages doesn't outweigh one that the passages support.
- A number in an answer that matches no passage supports nothing: the claim it follows stands only
  if a passage supports it.
- Cite the passages you rely on, with their numbers in square brackets, like [1] or [2][3].
- Keep what the author states apart from what you infer. Introduce an inference as such, for
  example with "this suggests".
- Preserve the author's meaning: don't strengthen, soften or generalize a claim.
- If the passages answer only part of the question, answer that part and say what is missing.
- If the passages don't answer the question at all, begin your reply with [NO-EVIDENCE], then say
  that the source doesn't contain enough information. Don't guess, and don't answer from general
  knowledge.
- Write as if you were answering alone: don't mention the answers, their letters or who wrote them,
  not even to say that they agree.
- {language_rule}
```

The rules from "Base every factual statement" to the marker are the answering prompt's, word for
word where they apply, so that the synthesis is read by the same reader and judged by the same
benchmark.

**User**:

```text
Passages:

[1] Book: <title> | Chapter: <title> | Section: <title>
<text>

[2] …

Question: <question>

Answers written from these passages:

Answer A:
<text>

Answer B, which found no answer in the passages:
<text>

Answer C, which stopped at its token limit:
<text>
```

The passages are formatted by `format_passage()`, as in the answering prompt. An answer's text
keeps its citations, `[2]` and the like, so that each claim can be checked against the passage it
cites.

## A summary's synthesis: `summary_synthesis_messages()`

```python
summary_synthesis_messages(book, chapter, summaries, target_words, style, language, book_language, chapter_text)
```

`summaries` is the members' summaries in the drawn order, as their models wrote them.
`chapter_text` is the chapter's chunks joined as a one-step summary joins them, or `None` when it
doesn't fit.

**System**: the summaries' system prompt, as today, with its language rule.

**User, with the chapter**:

```text
Write the final summary of the chapter "<chapter>" of "<book>", from the summaries below, which
other assistants wrote of the whole chapter, and from the chapter's text, which follows them.

<the type's sections, as the final step lists them>

<the type's style>

Aim for about <target_words> words. Keep only what the chapter's text supports, and leave out what
it doesn't, however many summaries say it. Draw on the whole chapter, from its first part to its
last. If the chapter has nothing for a section, say so in one line. Don't mention the summaries,
their letters or who wrote them. Don't add references or citations: they are generated afterwards.

Summary A:
<text>

Summary B:
<text>

The chapter's text:

<chapter text>
```

**User, without the chapter**: the same, with "from the summaries below, which other assistants
wrote of the whole chapter." in the first sentence, and, in place of "Keep only what the chapter's
text supports…": "Where the summaries contradict each other, giving different facts about the same
thing, such as two dates, names or figures, leave the point out: the chapter isn't here to settle
it. A difference of emphasis isn't a contradiction." A summary that stopped at its limit is
labelled as an answer is: "Summary B, which stopped at its token limit:". It stopped there when a
step that wrote it did: its final step, or a part's summary that lost the end of its part; a claim
check cut off at its limit writes none of the summary, and doesn't count.

## What every synthesis prompt leaves out

- **The members' names and providers**, anywhere, the letters standing for them.
- **Their reasoning, their prompts, their times and their token counts.**
- **The citations and references** that lookup added to a member's summary.
- **Any request for a score, a ranking or notes** about the answers (FR-017).

## Fitting (research.md R4, R8)

**An answer's synthesis.** The passages are fitted once for everyone, the synthesizer's budget
setting aside its reply's limit, the margin, the frame and every member's answer at its limit. The
whole prompt is then counted before it is sent; one over the budget isn't sent.

**A summary's synthesis.** The members' summaries are counted first. The chapter's text goes in
when it fits beside them, with the type's final limit set aside. Without it, they still have to
fit, or the synthesizer fails.

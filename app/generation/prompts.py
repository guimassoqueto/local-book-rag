"""Every prompt the application sends. Chat templates are the runtime's job: these are only messages."""

from collections.abc import Sequence
from dataclasses import dataclass

from app.generation.base import Message
from app.ingestion.chunker import Chunk
from app.ingestion.language import language_name, question_language

NO_EVIDENCE_MARKER = "[NO-EVIDENCE]"

# An ensemble's synthesis (specs/013-llm-ensemble, contracts/prompts.md). The rules from "Base every
# factual statement" to the marker are the answering prompt's, so that the same reader reads the
# synthesis. The members' answers come as drafts under letters, never with their models' names.
_SYNTHESIS_SYSTEM = f"""You write the final answer to a question about books, from numbered passages retrieved from them, and from answers that other assistants wrote from the same passages.

Follow these rules:
- Base every factual statement on the passages. Never add facts from memory, even well-known ones.
- Use the answers as drafts: keep what the passages support, and leave out what they don't, however many answers say it.
- Where the answers disagree, check the passages, and follow them.
- An answer that found nothing in the passages doesn't outweigh one that the passages support.
- A number in an answer that matches no passage supports nothing: the claim it follows stands only if a passage supports it.
- Cite the passages you rely on, with their numbers in square brackets, like [1] or [2][3].
- Keep what the author states apart from what you infer. Introduce an inference as such, for example with "this suggests".
- Preserve the author's meaning: don't strengthen, soften or generalize a claim.
- If the passages answer only part of the question, answer that part and say what is missing.
- If the passages don't answer the question at all, begin your reply with {NO_EVIDENCE_MARKER}, then say that the source doesn't contain enough information. Don't guess, and don't answer from general knowledge.
- Write as if you were answering alone: don't mention the answers, their letters or who wrote them, not even to say that they agree.
- {{language_rule}}"""  # noqa: E501

_QUESTION_ANSWERING_SYSTEM = f"""You answer questions about books, using numbered passages retrieved from them.

Follow these rules:
- Base every factual statement on the passages. Never add facts from memory, even well-known ones.
- Cite the passages you rely on, with their numbers in square brackets, like [1] or [2][3].
- Keep what the author states apart from what you infer. Introduce an inference as such, for example with "this suggests".
- Preserve the author's meaning: don't strengthen, soften or generalize a claim.
- If the passages answer only part of the question, answer that part and say what is missing.
- If the passages don't answer the question at all, begin your reply with {NO_EVIDENCE_MARKER}, then say that the source doesn't contain enough information. Don't guess, and don't answer from general knowledge.
- {{language_rule}}"""  # noqa: E501

_ABSTENTION_CHECK_SYSTEM = "You read replies to questions about books, and say whether each one informs its reader."

# The passages aren't sent: the check reads what the reply gives, not whether the passages support
# it. Asked to weigh the evidence, gpt-oss abstained on questions its passages answer. Asked to
# classify replies as answers or abstentions, gemma4 and qwen3.5 took partial answers that say
# what is missing for abstentions (.specify/bugs/unmarked-abstentions).
_ABSTENTION_CHECK_INSTRUCTIONS = """A reader asked the question below about a book, and got the reply below, written from passages of the book.

Does the reply give the reader any of the information the question asks for?
- YES if it gives what was asked, or some of it, even when it also says that something else is missing. An answer can be a negation, such as "No, he rejects it".
- NO if it only says that the passages don't contain what was asked, perhaps with what they say around it. A vague stand-in, such as "someone" for who, gives nothing.

Reply with one word: YES or NO.

Question: {question}

Reply:
{reply}"""  # noqa: E501

_SUMMARY_SYSTEM = """You write faithful summaries of book chapters, for a reader who needs to rely on them.

Follow these rules:
- Report only what the text says. Never add facts, opinions or context from memory.
- Preserve the author's meaning and argument structure: don't strengthen, soften or generalize a claim.
- Attribute claims to the author, rather than presenting them as established facts.
- {language_rule}"""  # noqa: E501

_MAP_INSTRUCTIONS = """Summarize the passages below, which are consecutive parts of the chapter "{chapter}".

Capture every argument, definition, example and conclusion: another step will combine this
with the rest of the chapter, and whatever you leave out is lost. Write continuous prose, not one
section per passage, in at most {max_words} words. Cover all the passages, up to the last one.

{sources}"""

_COLLAPSE_INSTRUCTIONS = """Merge the partial summaries below, which cover consecutive parts of the chapter "{chapter}",
into one summary of at most {max_words} words. Together they are too long for the next step, so
the limit comes first: keep every argument and conclusion, from the first part to the last, and
cut examples and details until it fits.

{summaries}"""

_FINAL_INSTRUCTIONS = """Write the final summary of the chapter "{chapter}" of "{book}", from the material below.

{sections}

{style}

Aim for about {target_words} words. Draw on the whole material, from its first part to its
last. If the material has nothing for a section, say so in one line. Don't add references or
citations: they are generated afterwards.

{material}"""

# An ensemble's summary (specs/013-llm-ensemble, contracts/prompts.md): the final step's prompt,
# from the members' whole summaries, and the chapter's text when it fits beside them.
_SUMMARY_SYNTHESIS_INSTRUCTIONS = """Write the final summary of the chapter "{chapter}" of "{book}", from the summaries below, which other assistants wrote of the whole chapter{source}

{sections}

{style}

Aim for about {target_words} words. {keep} Draw on the whole chapter, from its first part to its
last. If the chapter has nothing for a section, say so in one line. Don't mention the summaries,
their letters or who wrote them. Don't add references or citations: they are generated afterwards.

{summaries}{chapter_text}"""  # noqa: E501

_WITH_THE_CHAPTER = (
    ", and from the chapter's text, which follows them.",
    "Keep only what the chapter's text supports, and leave out what it doesn't, however many summaries say it.",
)
_WITHOUT_THE_CHAPTER = (
    ".",
    "Where the summaries contradict each other, giving different facts about the same thing, such as two dates, "
    "names or figures, leave the point out: the chapter isn't here to settle it. A difference of emphasis isn't a "
    "contradiction.",
)

_VERIFICATION_INSTRUCTIONS = """Check the summary below against the source passages.

List each claim in the summary that the passages don't support, or that they contradict,
quoting the claim and saying why. If every claim is supported, reply only with: All claims are
supported.

Summary:

{summary}

Source passages:

{sources}"""


def _language_rule(language: str | None) -> str:
    if language:
        return f"Write your reply in {language}, whatever the language of the passages."
    return "Write your reply in the language of the question, whatever the language of the passages."


def _summary_language(language: str | None, book_language: str | None) -> str | None:
    """The language chosen, or the book's. A book stores its language as a code, to be named."""
    return language or (language_name(book_language) if book_language else None)


def _summary_language_rule(language: str | None, book_language: str | None) -> str:
    if target := _summary_language(language, book_language):
        return f"Write in {target}, whatever the language of the text."
    return "Write in the language of the text."


# Shown in the reply's language: asked to translate them, qwen3.5 copied the English headings
# into Portuguese summaries, even with the language named.
_SECTIONS = {
    "English": (
        "Chapter overview",
        "Main thesis",
        "Main arguments",
        "Important concepts and definitions",
        "Supporting examples",
        "Relationships between concepts",
        "Important conclusions",
    ),
    "Portuguese": (
        "Visão geral do capítulo",
        "Tese principal",
        "Argumentos principais",
        "Conceitos e definições importantes",
        "Exemplos de apoio",
        "Relações entre conceitos",
        "Conclusões importantes",
    ),
    "Spanish": (
        "Visión general del capítulo",
        "Tesis principal",
        "Argumentos principales",
        "Conceptos y definiciones importantes",
        "Ejemplos de apoyo",
        "Relaciones entre conceptos",
        "Conclusiones importantes",
    ),
    "French": (
        "Vue d'ensemble du chapitre",
        "Thèse principale",
        "Arguments principaux",
        "Concepts et définitions importants",
        "Exemples à l'appui",
        "Relations entre les concepts",
        "Conclusions importantes",
    ),
    "German": (
        "Überblick über das Kapitel",
        "Hauptthese",
        "Hauptargumente",
        "Wichtige Begriffe und Definitionen",
        "Belegende Beispiele",
        "Beziehungen zwischen den Begriffen",
        "Wichtige Schlussfolgerungen",
    ),
    "Italian": (
        "Panoramica del capitolo",
        "Tesi principale",
        "Argomenti principali",
        "Concetti e definizioni importanti",
        "Esempi a sostegno",
        "Relazioni tra i concetti",
        "Conclusioni importanti",
    ),
}


def _sections(language: str | None) -> str:
    """The required sections, in the reply's language when they are known in it."""
    if language in _SECTIONS:
        headings = "\n".join(f"## {heading}" for heading in _SECTIONS[language])
        return f"Use exactly these sections, as Markdown headings:\n\n{headings}"
    headings = "\n".join(f"## {heading}" for heading in _SECTIONS["English"])
    instruction = "Use exactly these sections, as Markdown headings, translated into the language of your reply"
    return f"{instruction}:\n\n{headings}"


def _describe(chunk: Chunk) -> str:
    parts = [f"Book: {chunk.book_title}", f"Chapter: {chunk.chapter_title}"]
    if chunk.section_title:
        parts.append(f"Section: {chunk.section_title}")
    return " | ".join(parts)


def format_passage(number: int, chunk: Chunk) -> str:
    return f"[{number}] {_describe(chunk)}\n{chunk.text}"


def question_answering_messages(question: str, passages: Sequence[Chunk], language: str | None) -> list[Message]:
    """Build the messages for a question.

    Args:
        question: what the user asked.
        passages: the context, numbered from 1 in this order.
        language: the language to answer in. None means the question's, named when it can be
            identified: told only "the language of the question", gpt-oss answered some English
            questions in Spanish.
    """
    context = "\n\n".join(format_passage(number, chunk) for number, chunk in enumerate(passages, start=1))
    system = _QUESTION_ANSWERING_SYSTEM.format(language_rule=_language_rule(language or question_language(question)))
    return [
        Message("system", system),
        Message("user", f"Passages:\n\n{context}\n\nQuestion: {question}"),
    ]


@dataclass(frozen=True)
class PanelAnswer:
    """A member's answer as a synthesis gets it (specs/013-llm-ensemble, contracts/prompts.md).

    Attributes:
        text: the answer as the reader left it: its citations kept, an invented number as written,
            and the no-evidence marker removed.
        abstained: it found no answer in the passages.
        cut_off: it stopped at its token limit, so its end isn't all it had to say.
    """

    text: str
    abstained: bool = False
    cut_off: bool = False


def answer_letter(position: int) -> str:
    """The letter a synthesis gives the answer at this position of its drawn order: A, B and on."""
    return chr(ord("A") + position)


def synthesis_messages(
    question: str, passages: Sequence[Chunk], answers: Sequence[PanelAnswer], language: str | None
) -> list[Message]:
    """Build the messages that ask for an ensemble's final answer.

    Args:
        question: what the user asked.
        passages: the context every member got, numbered from 1 in this order.
        answers: the members' answers, in the drawn order, which their letters follow.
        language: the language to answer in. None means the question's, named as
            question_answering_messages() names it.
    """
    context = "\n\n".join(format_passage(number, chunk) for number, chunk in enumerate(passages, start=1))
    drafts = "\n\n".join(
        f"{_answer_heading(answer_letter(position), answer)}\n{answer.text}" for position, answer in enumerate(answers)
    )
    system = _SYNTHESIS_SYSTEM.format(language_rule=_language_rule(language or question_language(question)))
    user = f"Passages:\n\n{context}\n\nQuestion: {question}\n\nAnswers written from these passages:\n\n{drafts}"
    return [Message("system", system), Message("user", user)]


def _answer_heading(letter: str, answer: PanelAnswer) -> str:
    notes = []
    if answer.abstained:
        notes.append("found no answer in the passages")
    if answer.cut_off:
        notes.append("stopped at its token limit")
    return f"Answer {letter}, which {' and '.join(notes)}:" if notes else f"Answer {letter}:"


def abstention_check_messages(question: str, reply: str) -> list[Message]:
    """Ask whether a finished reply answers its question, or says the passages can't."""
    return [
        Message("system", _ABSTENTION_CHECK_SYSTEM),
        Message("user", _ABSTENTION_CHECK_INSTRUCTIONS.format(question=question, reply=reply)),
    ]


def map_messages(
    chapter: str, sources: str, max_words: int, language: str | None, book_language: str | None
) -> list[Message]:
    system = _SUMMARY_SYSTEM.format(language_rule=_summary_language_rule(language, book_language))
    user = _MAP_INSTRUCTIONS.format(chapter=chapter, sources=sources, max_words=max_words)
    return [Message("system", system), Message("user", user)]


def collapse_messages(
    chapter: str, summaries: str, max_words: int, language: str | None, book_language: str | None
) -> list[Message]:
    system = _SUMMARY_SYSTEM.format(language_rule=_summary_language_rule(language, book_language))
    user = _COLLAPSE_INSTRUCTIONS.format(chapter=chapter, summaries=summaries, max_words=max_words)
    return [Message("system", system), Message("user", user)]


def final_summary_messages(
    book: str,
    chapter: str,
    material: str,
    target_words: int,
    style: str,
    language: str | None,
    book_language: str | None,
) -> list[Message]:
    system = _SUMMARY_SYSTEM.format(language_rule=_summary_language_rule(language, book_language))
    user = _FINAL_INSTRUCTIONS.format(
        book=book,
        chapter=chapter,
        material=material,
        target_words=target_words,
        style=style,
        sections=_sections(_summary_language(language, book_language)),
    )
    return [Message("system", system), Message("user", user)]


def summary_synthesis_messages(
    book: str,
    chapter: str,
    summaries: Sequence[PanelAnswer],
    target_words: int,
    style: str,
    language: str | None,
    book_language: str | None,
    chapter_text: str | None,
) -> list[Message]:
    """Build the messages that ask for an ensemble's final summary.

    Args:
        book: the book's title.
        chapter: the chapter's title.
        summaries: the members' summaries, as their models wrote them, in the drawn order, which
            their letters follow. One whose step stopped at its token limit is labelled as such.
        target_words: the type's length.
        style: the type's style.
        language: the language asked for, if any.
        book_language: the book's, which is the default.
        chapter_text: the chapter's text, or None when it doesn't fit beside the summaries.
    """
    system = _SUMMARY_SYSTEM.format(language_rule=_summary_language_rule(language, book_language))
    drafts = "\n\n".join(
        f"{_summary_heading(answer_letter(position), summary)}\n{summary.text}"
        for position, summary in enumerate(summaries)
    )
    source, keep = _WITHOUT_THE_CHAPTER if chapter_text is None else _WITH_THE_CHAPTER
    user = _SUMMARY_SYNTHESIS_INSTRUCTIONS.format(
        book=book,
        chapter=chapter,
        source=source,
        sections=_sections(_summary_language(language, book_language)),
        style=style,
        target_words=target_words,
        keep=keep,
        summaries=drafts,
        chapter_text="" if chapter_text is None else f"\n\nThe chapter's text:\n\n{chapter_text}",
    )
    return [Message("system", system), Message("user", user)]


def _summary_heading(letter: str, summary: PanelAnswer) -> str:
    return f"Summary {letter}, which stopped at its token limit:" if summary.cut_off else f"Summary {letter}:"


def verification_messages(summary: str, sources: str) -> list[Message]:
    system = "You check summaries against their sources, and report only what the sources fail to support."
    return [
        Message("system", system),
        Message("user", _VERIFICATION_INSTRUCTIONS.format(summary=summary, sources=sources)),
    ]

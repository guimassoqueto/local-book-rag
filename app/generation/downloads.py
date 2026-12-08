"""The names of the Markdown files the Chat and Summarization tabs download: a summary
(specs/011-summary-download), and, with the ensemble on, an answer and each member's part
(specs/013-llm-ensemble)."""

import unicodedata
from collections.abc import Sequence

# A downloaded file's name leaves room for its folder: Windows' paths stop at 260 characters by
# default, and most file systems take 255 bytes for a name.
FILE_NAME_LIMIT = 100


def file_name(head: str, parts: Sequence[str]) -> str:
    """`<head>_<part>_<part>.md`, a name every system takes.

    Underscores separate the parts and hyphens the words. A name over the limit loses the end of
    its head, at a word when it can: the parts are what tell one file from another with the same
    head, such as a member's summary from the final one.

    Args:
        head: what the file is about, as name_part() writes it: a book's title, or a question.
        parts: the rest, each as name_part() writes it, in order.
    """
    rest = "".join(f"_{part}" for part in parts) + ".md"
    room = max(FILE_NAME_LIMIT - len(rest), 1)
    if len(head) > room:
        cut = head[:room]
        if head[room] != "-" and "-" in cut:
            cut = cut[: cut.rindex("-")]
        head = cut.rstrip("-")
    return head + rest


def name_part(text: str) -> str:
    """Lowercase words of letters and digits in any script, and the marks that combine with them,
    joined by hyphens. NFC keeps an accented letter one character, however its title was typed."""
    text = unicodedata.normalize("NFC", text.lower())
    kept = "".join(c if c.isalnum() or unicodedata.category(c).startswith("M") else " " for c in text)
    return "-".join(kept.split())

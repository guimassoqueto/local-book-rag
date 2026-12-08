import pytest

from app.generation.ensemble_answers import _ALL_ABSTAINED
from app.generation.prompts import _SECTIONS
from app.generation.question_answering import _NOTHING_RETRIEVED
from app.generation.summarization import _REFERENCES
from app.ingestion.language import known_language, language_name, question_language


def test_a_question_is_named_in_its_language():
    assert question_language("Por que Rubião enlouquece no fim do romance?") == "Portuguese"
    assert question_language("Why does Mill defend the liberty of thought and discussion?") == "English"


def test_no_language_is_named_when_it_would_be_a_guess():
    assert question_language("Why?") is None
    assert question_language("What does ao vencedor, as batatas mean?") is None


def test_a_language_without_a_name_here_is_left_to_the_model():
    assert question_language("Wat zegt Mill over de vrijheid van meningsuiting?") is None


@pytest.mark.parametrize(
    ("code", "name"), [("pt", "Portuguese"), ("pt-BR", "Portuguese"), ("en", "English"), ("nl", None)]
)
def test_a_book_language_is_named_for_prompts(code, name):
    assert language_name(code) == name


# The texts the application writes in a reply's language (.specify/bugs/english-only-strings)


@pytest.mark.parametrize(
    ("given", "name"),
    [
        ("Portuguese", "Portuguese"),
        ("portuguese", "Portuguese"),
        (" PORTUGUESE ", "Portuguese"),
        ("pt", "Portuguese"),
        ("pt-BR", "Portuguese"),
        ("de", "German"),
        ("Klingon", None),
        ("nl", None),
        ("", None),
        (None, None),
    ],
)
def test_a_language_is_known_by_its_name_in_any_case_or_its_code(given, name):
    assert known_language(given) == name


def test_every_language_a_reply_can_be_asked_in_has_its_texts(settings):
    # A language added to the configuration without them would get the English ones unnoticed.
    tables = {
        "the answer when nothing is retrieved": _NOTHING_RETRIEVED,
        "the abstention of every member": _ALL_ABSTAINED,
        "the references' heading": _REFERENCES,
        "the summary's sections": _SECTIONS,
    }
    asked = (*settings.generation.response_languages, *settings.languages.supported)
    missing = [
        (text, language)
        for text, table in tables.items()
        for language in asked
        if known_language(language) not in table
    ]

    assert missing == []

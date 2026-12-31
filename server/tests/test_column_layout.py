from io import BytesIO

from docx import Document

from src.adapters.pdf.column_layout import (
    reconstruct_columns,
    reconstruct_numbered_heading,
)
from src.adapters.word.formatter import WordFormatter
from src.domain.ocr import OcrPage, OcrWord, SourceBox
from src.domain.profiles import ProfileSettings


def _line(text: str, left: int, top: int, *, advance: int = 34) -> tuple[OcrWord, ...]:
    return tuple(
        OcrWord(word, False, SourceBox(x, top, x + advance - 8, top + 26))
        for i, word in enumerate(text.split())
        for x in (left + i * advance,)
    )


def test_columns_recover_the_missing_parallel_heading_and_keep_examples_with_it(
    profile_settings,
):
    source = (
        _line("Le féminin et le masculin", 489, 40, advance=55),
        _line("Observe les différences suivantes", 62, 120),
        _line("Masculin", 887, 213, advance=101),
        _line("la petite fille", 150, 360),
        _line("le petit garçon", 715, 360),
        _line("ma meilleure amie", 150, 434) + _line("mon meilleur ami", 715, 433),
        _line("une chemise verte", 150, 506),
        _line("un pantalon vert", 715, 507),
        _line("On dit une tortue", 162, 578) + _line("On dit un lézard", 719, 579),
    )
    recovered_boxes = []

    def recover_heading(box):
        recovered_boxes.append(box)
        return _line("Féminin", 240, 212, advance=96)

    paragraphs = reconstruct_columns(source, 1200, 900, recover_heading)
    assert len(recovered_boxes) == 1
    assert recovered_boxes[0].left < 240 < recovered_boxes[0].right < 600
    assert paragraphs is not None
    assert [" ".join(w.text for w in p.words) for p in paragraphs] == [
        "Le féminin et le masculin",
        "Observe les différences suivantes",
        "Féminin",
        "la petite fille",
        "ma meilleure amie",
        "une chemise verte",
        "On dit une tortue",
        "Masculin",
        "le petit garçon",
        "mon meilleur ami",
        "un pantalon vert",
        "On dit un lézard",
    ]

    result = WordFormatter().format_text_pages(
        [OcrPage(1, source, paragraphs=paragraphs)],
        ProfileSettings(**profile_settings, heading_font_size=26),
    )
    output = Document(BytesIO(result))
    assert [p.text for p in output.paragraphs if p.style.name == "Titre de leçon"] == [
        "Le féminin et le masculin"
    ]
    assert (
        next(
            p for p in output.paragraphs if p.style.name == "Titre de leçon"
        ).style.font.size.pt
        == 26
    )
    assert (
        next(p for p in output.paragraphs if p.text == "la petite fille")
        .runs[0]
        .font.size.pt
        == profile_settings["font_size"]
    )
    assert [
        p.text for p in output.paragraphs if p.style.name == "Rubrique d’adaptation"
    ] == ["Féminin", "Masculin"]


def test_continuous_prose_with_ordinary_spaces_is_not_split_into_columns():
    source = tuple(
        _line("Les élèves lisent une ligne complète de texte ordinaire.", 470, y)
        for y in (90, 180, 270, 360, 450)
    )
    assert reconstruct_columns(source, 1200, 900, lambda _: ()) is None


def test_numbered_heading_collects_two_centered_lines_before_the_body():
    source = (
        _line("Un texte assez court", 42, 220),
        _line("Le singulier et le pluriel", 503, 78),
        _line("des noms", 567, 111),
        _line("Autre texte", 65, 260),
    )
    paragraphs = reconstruct_numbered_heading(source, 1200, 1100)

    assert paragraphs is not None
    assert paragraphs[0].role == "title"
    assert " ".join(w.text for w in paragraphs[0].words) == (
        "Le singulier et le pluriel des noms"
    )
    assert [paragraph.words for paragraph in paragraphs[1:]] == [source[0], source[3]]
    assert reconstruct_numbered_heading((source[0], source[3]), 1200, 1100) is None

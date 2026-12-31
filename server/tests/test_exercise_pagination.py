import shutil
from io import BytesIO

import pytest
from PIL import Image
from pypdfium2 import PdfDocument

from src.adapters.review.document import Review, render_document
from src.adapters.word.formatter import WordFormatter
from src.domain.ocr import (
    Exercise,
    OcrPage,
    OcrParagraph,
    OcrTable,
    OcrWord,
    SourceBox,
    SourceFigure,
)
from src.domain.profiles import ProfileSettings


def test_review_maps_repeated_printed_numbers_by_physical_page(tmp_path):
    if not shutil.which("libreoffice"):
        pytest.skip("LibreOffice est nécessaire pour vérifier les feuilles rendues.")
    profile = ProfileSettings(
        name="Recette pagination",
        font="DejaVu Sans",
        font_size=24,
        line_spacing=1,
        bold=False,
        page_layout="portrait",
    )
    pages = [
        OcrPage(
            2,
            tuple((OcrWord(f"Première source {i}", False),) for i in range(30)),
            source_label="131",
        ),
        OcrPage(5, ((OcrWord("Seconde source", False),),), source_label="131"),
        OcrPage(7, ((OcrWord("Troisième source", False),),), printed_number="9"),
    ]
    path = tmp_path / "pages.docx"
    path.write_bytes(WordFormatter().format_text_pages(pages, profile))
    review = Review(path)
    for page in pages:
        review.store_page(page.number, page)
    review.start([2, 5, 7], profile, format_alerts={})
    state = review.state()
    assert state["mapping"] == {"2": [1, 2], "5": [3], "7": [4]}
    assert state["labels"] == {"2": "131", "5": "131"}
    with PdfDocument(path.with_suffix(".pdf")) as pdf:
        assert "Source PDF 7" in pdf[3].get_textpage().get_text_range()


def test_exercise_limit_counts_starts_on_the_rendered_sheet(tmp_path):
    if not shutil.which("libreoffice"):
        pytest.skip("LibreOffice est nécessaire pour vérifier les feuilles rendues.")
    profile = ProfileSettings(
        name="Recette plafond",
        font="DejaVu Sans",
        font_size=24,
        line_spacing=1,
        bold=False,
        page_layout="portrait",
        max_exercises_per_page=2,
    )
    text = [
        "Exercice 1",
        *(f"Ligne du premier exercice {n}" for n in range(18)),
        "Exercice 2",
        "Première question courte.",
        "Exercice 3",
        "Seconde question courte.",
    ]
    page = OcrPage(1, tuple((OcrWord(line, False),) for line in text))
    path = tmp_path / "plafond.docx"
    path.write_bytes(WordFormatter().format_text_pages([page], profile))
    review = Review(path)
    review.store_page(1, page)
    review.start([1], profile, format_alerts={})
    assert review.state()["mapping"] == {"1": [1, 2]}
    with PdfDocument(path.with_suffix(".pdf")) as pdf:
        assert "Exercice 2" not in pdf[0].get_textpage().get_text_range()
        second = pdf[1].get_textpage().get_text_range()
        assert "Exercice 2" in second and "Exercice 3" in second


def test_exercise_limit_counts_both_halves_of_the_same_sheet(tmp_path):
    if not shutil.which("libreoffice"):
        pytest.skip("LibreOffice est nécessaire pour vérifier les feuilles rendues.")
    profile = ProfileSettings(
        name="Recette plafond",
        font="DejaVu Sans",
        font_size=24,
        line_spacing=1,
        bold=False,
        page_layout="double_a5",
        max_exercises_per_page=2,
    )
    lines = [
        text
        for number in range(1, 4)
        for text in (
            f"Exercice {number}",
            *(f"Ligne {number}.{index}" for index in range(4)),
        )
    ]
    page = OcrPage(1, tuple((OcrWord(line, False),) for line in lines))
    path = tmp_path / "double-a5.docx"
    path.write_bytes(
        WordFormatter().format_text_pages(
            [page], profile.model_copy(update={"max_exercises_per_page": None})
        )
    )
    natural, _ = render_document(path, profile.font, double_a5=True)
    assert len(natural) == 1 and "Exercice 3" in natural[0]
    path.write_bytes(WordFormatter().format_text_pages([page], profile))
    capped, _ = render_document(
        path, profile.font, double_a5=True, exercise_alerts={}, max_exercises=2
    )
    assert len(capped) == 2 and "Exercice 3" in capped[1]
    assert "Exercice 1" in capped[0] and "Exercice 2" in capped[0]


def paragraph(text, role="body"):
    return OcrParagraph((OcrWord(text, False),), role)


def table(rows):
    return OcrTable(
        tuple(((OcrWord(f"Carte {i}", False),),) for i in range(1, rows + 1)),
        (100,),
    )


def render(
    tmp_path, blocks, start, *, layout="portrait", alerts=None, continuation=None
):
    if not shutil.which("libreoffice"):
        pytest.skip("LibreOffice est nécessaire pour vérifier les pages rendues.")
    profile = ProfileSettings(
        name="Recette pagination",
        font="DejaVu Sans",
        font_size=24,
        line_spacing=1,
        bold=False,
        page_layout=layout,
        fit_tables=True,
    )
    box = SourceBox(0, 0, 100, 100)
    exercises = (
        (Exercise(start, len(blocks), box, 1),)
        if continuation is None
        else (
            Exercise(start, continuation, box, 1),
            Exercise(continuation, len(blocks), box),
        )
    )
    page = OcrPage(
        1,
        (),
        paragraphs=tuple(blocks),
        exercises=exercises,
    )
    path = tmp_path / "exercices.docx"
    path.write_bytes(WordFormatter().format_text_pages([page], profile))
    pages, warning = render_document(
        path,
        profile.font,
        double_a5=layout == "double_a5",
        exercise_alerts=alerts if alerts is not None else {},
    )
    assert pages, warning
    return pages


def test_moves_the_whole_exercise_when_the_table_fits_on_a_fresh_page(tmp_path):
    intro = [paragraph(f"Préparation {i}") for i in range(17)]
    pages = render(
        tmp_path,
        [
            *intro,
            paragraph("Observe le tableau.", "instruction"),
            table(10),
            paragraph("Quelle carte choisir ?"),
        ],
        len(intro),
    )

    assert "Préparation 16" in pages[0]
    assert "Observe le tableau." not in pages[0]
    assert len(pages) == 2
    assert all(
        text in pages[1]
        for text in (
            "Observe le tableau.",
            "Carte 1",
            "Carte 10",
            "Quelle carte choisir ?",
        )
    )


def test_splits_an_oversized_exercise_between_questions(tmp_path):
    intro = [paragraph(f"Préparation {i}") for i in range(17)]
    questions = []
    for letter, name in zip(
        "bcde", ("suivante", "milieu", "avant-fin", "dernière"), strict=True
    ):
        questions.extend(
            (
                paragraph(f"{letter}) Question {name} ?"),
                paragraph("\n".join(f"Réponse {name} {i}" for i in range(5)), "answer"),
            )
        )
    pages = render(
        tmp_path,
        [
            *intro,
            paragraph("Observe le tableau.", "instruction"),
            paragraph("a) Quelle carte choisir ?"),
            table(5),
            *questions,
        ],
        len(intro),
    )

    assert "Observe le tableau." not in pages[0]
    assert all(
        text in pages[1]
        for text in ("Observe le tableau.", "Quelle carte choisir ?", "Carte 5")
    )
    for name in ("suivante", "milieu", "avant-fin", "dernière"):
        assert any(
            f"Question {name} ?" in page and f"Réponse {name} 4" in page
            for page in pages
        )
    # The downloadable DOCX keeps the same question boundaries on its own.
    rerendered, _ = render_document(tmp_path / "exercices.docx", "DejaVu Sans")
    assert rerendered == pages


def test_keeps_the_exercise_on_one_half_of_the_double_a5_sheet(tmp_path):
    intro = [paragraph(f"Préparation {i}") for i in range(10)]
    alerts = {}
    render(
        tmp_path,
        [
            *intro,
            paragraph("JE M’ENTRAÎNE", "section"),
            paragraph("Observe le tableau.", "instruction"),
            table(6),
            paragraph("Quelle carte choisir ?"),
        ],
        len(intro) + 1,
        layout="double_a5",
        alerts=alerts,
    )

    with PdfDocument(tmp_path / "exercices.pdf") as pdf:
        halves = []
        for page in pdf:
            text = page.get_textpage()
            try:
                middle = page.get_width() / 2
                halves.extend(
                    (
                        text.get_text_bounded(right=middle),
                        text.get_text_bounded(left=middle),
                    )
                )
            finally:
                text.close()
                page.close()
    assert "Préparation 9" in halves[0]
    assert "Observe le tableau." not in halves[0]
    assert "JE M’ENTRAÎNE" not in halves[0]
    assert any(
        all(
            text in half
            for text in ("JE M’ENTRAÎNE", "Observe le tableau.", "Carte 6", "choisir ?")
        )
        for half in halves[1:]
    )
    assert not alerts.get(1)


def test_moves_consecutive_rubric_headings_with_the_first_exercise_in_a3(tmp_path):
    intro = [paragraph(f"Préparation {i}") for i in range(16)]
    subject = OcrParagraph(
        (OcrWord("GRANDEURS ET MESURES", False),), label="PageHeader"
    )
    pages = render(
        tmp_path,
        [
            *intro,
            subject,
            paragraph("JE M’ENTRAÎNE", "section"),
            paragraph("Observe le tableau.", "instruction"),
            table(10),
        ],
        len(intro) + 2,
        layout="a3_landscape",
    )

    assert "Préparation 15" in pages[0]
    assert "GRANDEURS ET MESURES" not in pages[0]
    assert all(
        text in pages[1]
        for text in (
            "GRANDEURS ET MESURES",
            "JE M’ENTRAÎNE",
            "Observe le tableau.",
            "Carte 10",
        )
    )


def test_alerts_when_the_first_question_and_its_support_exceed_a_page(tmp_path):
    alerts = {}
    render(
        tmp_path,
        [
            paragraph("Observe le tableau.", "instruction"),
            table(31),
            paragraph("Quelle carte choisir ?"),
        ],
        0,
        alerts=alerts,
    )

    assert any(
        "Exercice 1" in text and "format plus grand" in text for text in alerts[1]
    )


def test_unifies_illustrated_subquestions_split_during_extraction(tmp_path):
    intro = [paragraph(f"Préparation {i}") for i in range(14)]
    image = BytesIO()
    Image.new("RGB", (140, 140), "blue").save(image, format="PNG")
    figure = SourceFigure(SourceBox(0, 0, 140, 140), image.getvalue(), 56)
    pages = render(
        tmp_path,
        [
            *intro,
            paragraph("Calcule les volumes.", "instruction"),
            figure,
            paragraph("Contenance du bocal ______ L.", "answer"),
            figure,
            paragraph("Contenance de la gourde ______ L.", "answer"),
        ],
        len(intro),
        continuation=len(intro) + 3,
    )

    assert "Préparation 13" in pages[0]
    assert "Calcule les volumes." not in pages[0]
    assert all(
        text in pages[1]
        for text in ("Calcule les volumes.", "du bocal", "de la gourde")
    )


def test_keeps_a_numbered_exercise_from_native_pdf_text_together(tmp_path):
    if not shutil.which("libreoffice"):
        pytest.skip("LibreOffice est nécessaire pour vérifier les pages rendues.")
    profile = ProfileSettings(
        name="Recette pagination",
        font="DejaVu Sans",
        font_size=24,
        line_spacing=1,
        bold=False,
        page_layout="portrait",
    )
    lines = (
        *(f"Préparation {i}" for i in range(18)),
        "Exercice 1",
        "Observe les nombres.",
        "La suite est ordonnée.",
        "Le nombre 42 convient.",
        "Quel est le nombre suivant ?",
    )
    path = tmp_path / "texte.docx"
    path.write_bytes(WordFormatter().format_text_pages([lines], profile))
    pages, warning = render_document(path, profile.font, exercise_alerts={})
    assert pages, warning
    assert "Préparation 17" in pages[0]
    assert "Exercice 1" not in pages[0]
    assert "Exercice 1" in pages[1] and "Quel est le nombre suivant ?" in pages[1]

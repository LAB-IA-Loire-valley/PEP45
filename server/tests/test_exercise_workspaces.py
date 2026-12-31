"""Check the space available to the pupil in the rendered document."""

import json
import re
import shutil
from dataclasses import replace
from io import BytesIO
from uuid import uuid4

import pytest
from docx import Document
from PIL import Image, ImageDraw
from pypdf import PdfReader
from pypdfium2 import PdfDocument
from pypdfium2 import raw as pdfium

from src.adapters.exercises.exercise_review import check_exercises
from src.adapters.exercises.structure import group_exercises
from src.adapters.review.document import Review, render_document
from src.adapters.word.formatter import WordFormatter
from src.domain.ocr import (
    Exercise,
    OcrPage,
    OcrParagraph,
    OcrWord,
    SourceBox,
    SourceFigure,
    WorkHint,
)
from src.domain.profiles import Profile, ProfileSettings


def _paragraph(text, role="body"):
    return OcrParagraph((OcrWord(text, False),), role)


def _point():
    image = Image.new("RGB", (110, 110), "white")
    draw = ImageDraw.Draw(image)
    draw.line((73, 73, 93, 93), fill="black", width=5)
    draw.line((73, 93, 93, 73), fill="black", width=5)
    data = BytesIO()
    image.save(data, format="PNG")
    return SourceFigure(SourceBox(50, 80, 160, 190), data.getvalue(), 26)


def _page(*blocks):
    return OcrPage(
        1,
        (),
        paragraphs=blocks,
        exercises=(Exercise(0, len(blocks), SourceBox(0, 0, 520, 390), 5),),
    )


def _settings(**changes):
    return ProfileSettings(
        **{
            "name": "Recette",
            "font": "DejaVu Sans",
            "font_size": 24,
            "line_spacing": 1.5,
            "bold": False,
            "page_layout": "double_a5",
            **changes,
        }
    )


def test_vision_interprets_the_complete_instruction_and_preserves_its_target(tmp_path):
    text = (
        "Observe la figure et les repères donnés. " * 4
        + "Trace un cercle de rayon 3 cm."
    )
    page = _page(_paragraph(text, "instruction"), _point())
    image = BytesIO()
    Image.new("RGB", (520, 390), "white").save(image, format="PNG")
    calls = []

    def review(payload):
        calls.append(payload)
        return json.dumps(
            {
                "cases": 0,
                "blancs": 0,
                "dessins": 1,
                "coupe": False,
                "action": "tracer",
                "bloc": 2,
            }
        )

    result = check_exercises(image.getvalue(), page, "local", review)
    assert len(calls) == 1
    assert text in calls[0]["prompt"]
    assert result.exercises[0].work.kind == "trace"
    assert result.exercises[0].work.block == 1
    assert result.paragraphs == page.paragraphs
    store = Review(tmp_path / "answer.docx")
    store.store_page(1, result)
    assert (
        store.read_page({"changes": {}}, 1).exercises[0].work
        == result.exercises[0].work
    )


def test_invalid_visual_target_is_flagged_and_cannot_move_a_support():
    page = _page(_paragraph("Trace un cercle de rayon 3 cm.", "instruction"), _point())
    image = BytesIO()
    Image.new("RGB", (520, 390), "white").save(image, format="PNG")
    result = check_exercises(
        image.getvalue(),
        page,
        "local",
        lambda _: (
            '{"cases":0,"blancs":0,"dessins":1,"coupe":false,"action":"tracer","bloc":9}'
        ),
    )
    assert result.exercises[0].work is None
    assert result.paragraphs == page.paragraphs
    assert any("espace" in alert for alert in result.alerts)


def test_short_answers_keep_the_unit_on_the_same_line_in_word():
    page = _page(
        _paragraph("Calcule la quantité.", "instruction"),
        _paragraph("Il y a __ L et __ cL.", "answer"),
    )
    doc = Document(
        BytesIO(WordFormatter().format_text_pages([page], _settings(font_size=14)))
    )
    answer = doc.paragraphs[1]
    assert answer.text.replace("\u00a0", " ") == "Il y a __ L et __ cL."
    assert "__\u00a0L" in answer.text and "__\u00a0cL" in answer.text
    blanks = [run for run in answer.runs if run.text == "__"]
    assert len(blanks) == 2
    assert all(run._r.xpath("w:rPr/w:w") for run in blanks)
    assert not any(
        run._r.xpath("w:rPr/w:w") for run in answer.runs if run.text in ("L", "cL.")
    )


def test_measurement_in_an_observation_does_not_create_a_drawing_zone():
    page = _page(
        _paragraph("Observe le cercle de rayon 3 cm.", "instruction"), _point()
    )
    doc = Document(BytesIO(WordFormatter().format_text_pages([page], _settings())))
    assert doc.paragraphs[1].paragraph_format.space_before is None


def _render(tmp_path, page, settings):
    if not shutil.which("libreoffice"):
        pytest.skip("Le contrôle de la géométrie nécessite LibreOffice.")
    path = tmp_path / "test.docx"
    path.write_bytes(WordFormatter().format_text_pages([page], settings))
    alerts = {}
    rendered, _ = render_document(
        path, settings.font, double_a5=True, exercise_alerts=alerts
    )
    assert rendered
    return path.with_suffix(".pdf"), alerts


def test_rendered_blanks_are_wide_enough_and_keep_their_unit(tmp_path):
    page = _page(
        _paragraph("Calcule la quantité.", "instruction"),
        _paragraph("Sur la table d’Aya, il y a __ L __ cL.", "answer"),
    )
    path, alerts = _render(tmp_path, page, _settings())
    assert not alerts.get(1)
    with PdfDocument(path) as pdf:
        text = pdf[0].get_textpage()
        chars = text.get_text_range()
        for match in re.finditer(r"__\s*(?:L|cL)", chars):
            start = text.get_charbox(match.start())
            end = text.get_charbox(match.start() + 1)
            unit = text.get_charbox(match.end() - 1)
            assert end[2] - start[0] >= 24 * 72 / 25.4
            assert abs(unit[1] - start[1]) < 10
        assert chars.count("__") == 2


def test_missing_pdf_bookmarks_are_reported_as_unavailable_checks(
    tmp_path, monkeypatch
):
    from pdf_samples import build_pdf

    from src.adapters.review import document

    def convert(source, work, converter, **options):
        work.mkdir()
        pdf = work / "test.pdf"
        pdf.write_bytes(build_pdf(b"BT /F1 14 Tf 50 320 Td (12) Tj ET"))
        return pdf, {}, (), ""

    monkeypatch.setattr(document, "_convert_word", convert)
    monkeypatch.setattr(document.shutil, "which", lambda binary: binary)
    page = _page(
        _paragraph("Calcule la quantité.", "instruction"),
        _paragraph("Il y a __ L.", "answer"),
    )
    path = tmp_path / "test.docx"
    settings = _settings()
    path.write_bytes(WordFormatter().format_text_pages([page], settings))
    alerts = {}
    mapping = {}
    rendered, _ = render_document(
        path,
        settings.font,
        exercise_alerts=alerts,
        source_pages=mapping,
        max_exercises=2,
    )
    assert rendered and not mapping
    assert len(alerts[1]) == 2
    assert any("Contrôle de la pagination indisponible" in msg for msg in alerts[1])
    assert all("signet" in msg.casefold() for msg in alerts[1])
    assert all("indisponible" in msg for msg in alerts[1])


def test_missing_unit_bookmark_is_not_a_measured_overflow(tmp_path):
    from test_pdf_tables import marked_pdf

    from src.adapters.pdf.pdf_workspaces import check_workspaces

    page = _page(
        _paragraph("Calcule la quantité.", "instruction"),
        _paragraph("Il y a __ L.", "answer"),
    )
    document = Document(BytesIO(WordFormatter().format_text_pages([page], _settings())))
    marks = document.element.xpath(".//w:bookmarkStart/@w:name")
    start = next(
        name for name in marks if name.startswith("PepWork") and name.endswith("B")
    )
    assert start[:-1] + "U" in marks
    pdf = marked_pdf(
        tmp_path,
        (b"BT /F1 14 Tf 50 320 Td (12) Tj ET",),
        [(start, 0, 50, 340), (start[:-1] + "E", 0, 155, 340)],
    )
    issues = check_workspaces(pdf, document, double_a5=False)
    assert len(issues) == 1
    assert "indisponible" in issues[0].message
    assert "signet" in issues[0].message.casefold()


def test_oversize_circle_reports_lack_of_horizontal_room_in_double_a5(tmp_path):
    page = _page(
        _paragraph("Trace un cercle de centre A et de diamètre 14 cm.", "instruction"),
        _point(),
    )
    path, alerts = _render(tmp_path, page, _settings(font_size=16))
    assert any("tracé" in issue and "largeur" in issue for issue in alerts[1])
    with PdfReader(path) as pdf:
        assert "14 cm" in pdf.pages[0].extract_text()


def test_circle_has_room_on_all_sides_in_the_rendered_column(tmp_path):
    page = _page(
        _paragraph("Trace un cercle de centre A et de diamètre 8 cm.", "instruction"),
        _point(),
    )
    path, alerts = _render(tmp_path, page, _settings())
    assert not alerts.get(1)
    with PdfDocument(path) as pdf:
        source = pdf[0]
        marker = next(source.get_objects(filter=[pdfium.FPDF_PAGEOBJ_IMAGE]))
        left, bottom, right, top = marker.get_bounds()
        required = 45 * 72 / 25.4
        assert left - 36 >= required - 1
        assert source.get_width() / 2 - 36 - right >= required - 1
        assert bottom - 65 >= required - 1
        assert top + required <= source.get_height() - 36 + 1


def test_recomposition_recalculates_radius_and_width_without_another_model_call(
    tmp_path,
):
    if not shutil.which("libreoffice"):
        pytest.skip("Le contrôle de la géométrie nécessite LibreOffice.")

    page = _page(
        _paragraph("Trace un cercle de centre A et de rayon 3 cm.", "instruction"),
        _point(),
        _paragraph("Il y a __ L.", "answer"),
    )
    page = replace(
        page, exercises=(replace(page.exercises[0], work=WorkHint("trace", 1)),)
    )
    settings = Profile(id=uuid4(), **_settings(font_size=14).model_dump())
    path = tmp_path / "answer.docx"
    path.write_bytes(WordFormatter().format_text_pages([page], settings))
    review = Review(path)
    review.store_page(1, page)
    review.start([1], settings, format_alerts={})
    state = review.state()
    before = Document(path)
    assert before.paragraphs[1].paragraph_format.space_before.mm == pytest.approx(
        35, abs=0.1
    )
    state["settings"] = {"font_size": 24}
    review.update(
        state,
        1,
        {"0": "Trace un cercle de centre A et de diamètre 8 cm."},
        False,
        settings,
        settings_changed=True,
    )
    updated = Document(review.result(review.state()))
    assert updated.paragraphs[1].paragraph_format.space_before.mm == pytest.approx(
        45, abs=0.1
    )
    assert updated.paragraphs[2].text == "Il y a __\u00a0L."
    assert review.read_page(review.state(), 1).exercises[0].work == WorkHint("trace", 1)


def test_compass_target_is_not_the_first_decoration_on_a_page():
    page = _page(
        _paragraph("Trace un cercle de diamètre 8 cm.", "instruction"),
        _point(),
        _point(),
    )
    page = replace(
        page, exercises=(replace(page.exercises[0], work=WorkHint("trace", 2)),)
    )
    doc = Document(BytesIO(WordFormatter().format_text_pages([page], _settings())))
    assert doc.paragraphs[1].paragraph_format.space_before is None
    assert doc.paragraphs[2].paragraph_format.space_before.mm == pytest.approx(
        45, abs=0.1
    )


def test_numeric_question_reserves_a_line_even_next_to_a_pictogram():
    question = "3 Saïd achète 6 bouteilles. Quelle quantité d’eau a-t-il achetée ?"
    initial = _page(_paragraph(question, "instruction"), _point())
    page = group_exercises(initial)
    answer = page.paragraphs[-1]
    assert answer.role == "answer"
    assert answer.label == "WritingLine"
    assert page.exercises[0].end == len(page.paragraphs)
    doc = Document(BytesIO(WordFormatter().format_text_pages([page], _settings())))
    assert doc.paragraphs[0].text == question
    assert doc.paragraphs[-1].text.strip("_") == ""
    assert any(
        "PepWork" in name
        for name in doc.paragraphs[-1]._p.xpath("./w:bookmarkStart/@w:name")
    )
    assert doc.paragraphs[1].paragraph_format.keep_with_next
    assert doc.paragraphs[-1].paragraph_format.keep_together


def test_existing_blank_or_long_form_question_does_not_gain_an_extra_line():
    for text in (
        "3 Combien de litres ? ____ L.",
        "4 Explique comment tu as trouvé la réponse.",
    ):
        page = group_exercises(_page(_paragraph(text, "instruction"), _point()))
        assert len(page.paragraphs) == 2


def test_suggested_line_does_not_count_as_a_missing_source_blank():
    page = group_exercises(
        _page(
            _paragraph("4 Quelle quantité d’eau reste-t-il ?", "instruction"), _point()
        )
    )
    image = BytesIO()
    Image.new("RGB", (520, 390), "white").save(image, format="PNG")
    result = check_exercises(
        image.getvalue(),
        page,
        "local",
        lambda _: (
            '{"cases":0,"blancs":1,"dessins":1,"coupe":false,"action":"reponse_courte","bloc":3}'
        ),
    )
    assert not result.alerts
    assert result.exercises[0].work == WorkHint("short", 2)

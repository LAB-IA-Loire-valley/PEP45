from io import BytesIO

import pytest
from ocr_samples import build_scan
from pdf_samples import build_pdf
from PIL import Image

from src.adapters.ai.surya_reader import parse_surya_page
from src.adapters.pdf import ocr
from src.domain.ocr import (
    OcrError,
    OcrPage,
    OcrParagraph,
    OcrTable,
    OcrWord,
    SourceFigure,
)


def raster_bytes():
    output = BytesIO()
    with Image.new("RGB", (200, 300), "white") as image:
        image.save(output, "PNG")
    return output.getvalue()


def test_surya_turns_html_tables_into_cells_and_preserves_a_formula_crop():
    prediction = {
        "image_bbox": [0, 0, 100, 150],
        "blocks": [
            {
                "label": "Table",
                "bbox": [10, 10, 90, 45],
                "html": "<table><tr><th colspan='2'>Mesures</th></tr><tr><td>AB</td><td>9 cm</td></tr></table>",
            },
            {
                "label": "Equation",
                "bbox": [15, 60, 85, 82],
                "html": "<math>12 \\div 3</math>",
            },
            {
                "label": "Picture",
                "bbox": [20, 90, 80, 120],
                "html": "<p class='img-desc'>Une figure inventée</p>",
            },
        ],
    }
    result = parse_surya_page(
        raster_bytes(), prediction, page_number=2, width_points=400
    )
    table, formula, picture = result.paragraphs
    assert isinstance(table, OcrTable)
    assert table.merges == ((0, 0, 0, 1),)
    assert table.header_rows == 1
    assert table.cells[1][1][0].text == "9 cm"
    assert isinstance(formula, SourceFigure) and formula.kind == "formula"
    assert formula.box.top == 120
    assert isinstance(picture, SourceFigure)
    assert set(result.figures) == {formula, picture}
    assert not result.lines


def test_surya_rejects_empty_response_for_an_inked_page():
    with Image.new("RGB", (200, 300), "black") as image:
        output = BytesIO()
        image.save(output, "PNG")
    with pytest.raises(OcrError):
        parse_surya_page(
            output.getvalue(),
            {"image_bbox": [0, 0, 200, 300], "blocks": []},
            page_number=1,
            width_points=400,
        )


def test_surya_reads_labels_from_a_standalone_diagram():
    result = parse_surya_page(
        raster_bytes(),
        {
            "image_bbox": [0, 0, 200, 300],
            "blocks": [
                {
                    "label": "Diagram",
                    "bbox": [0, 0, 200, 300],
                    "html": '<p>12 cm</p><p class="img-desc">Description proposée</p>',
                }
            ],
        },
        page_number=1,
        width_points=140,
        standalone_figure=True,
    )
    assert [word.text for row in result.lines for word in row] == ["12 cm"]
    assert result.figures and not result.needs_layout_review


def test_surya_keeps_word_boundaries_across_html_line_breaks():
    result = parse_surya_page(
        raster_bytes(),
        {
            "image_bbox": [0, 0, 100, 150],
            "blocks": [
                {
                    "label": "SectionHeader",
                    "bbox": [10, 10, 90, 30],
                    "html": "<p>Le présent des verbes<br>avoir et être</p>",
                }
            ],
        },
        page_number=1,
        width_points=400,
    )
    assert result.paragraphs[0].words[0].text == "Le présent des verbes avoir et être"


def test_native_visual_pdf_keeps_exact_digits_with_no_ocr(monkeypatch):
    source = build_pdf(
        b"BT /F1 14 Tf 50 350 Td (25 / 5 = ___) Tj ET\n0 0 0 RG 50 315 m 150 315 l S"
    )

    def unexpected(*args, **kwargs):
        pytest.fail("OCR called for native text")

    monkeypatch.setattr(ocr, "_recognize_raster", unexpected)
    with ocr.open_pdf_ocr(source, read_surya=unexpected) as recognize:
        page = recognize(1)
    assert any(
        "25 / 5 = ___" in p.words[0].text
        for p in page.paragraphs
        if isinstance(p, OcrParagraph)
    )


def test_failed_surya_falls_back_to_tesseract_and_marks_page(monkeypatch):
    def unavailable(*args, **kwargs):
        raise OcrError("Surya indisponible")

    def fallback(_image, page_number, **_):
        return OcrPage(page_number, ((OcrWord("Texte lu", False),),))

    monkeypatch.setattr(ocr, "_recognize_raster", fallback)
    with ocr.open_pdf_ocr(build_scan(), read_surya=unavailable) as recognize:
        page = recognize(1)
    assert page.lines[0][0].text == "Texte lu"
    assert page.needs_layout_review


def test_surya_reads_a_mixed_raster_and_keeps_native_text_once(monkeypatch):
    calls = []

    def surya(image, page_number, width_points):
        calls.append(page_number)
        return parse_surya_page(
            image,
            {
                "image_bbox": [0, 0, 100, 100],
                "blocks": [
                    {
                        "label": "Text",
                        "bbox": [10, 21, 45, 25],
                        "html": "<p>Exercice de lecture</p>",
                    },
                    {
                        "label": "Text",
                        "bbox": [10, 34, 65, 50],
                        "html": "<p>Le chat dort.</p>",
                    },
                    {
                        "label": "Text",
                        "bbox": [10, 61, 45, 67],
                        "html": "<p>Exercice de lecture</p>",
                    },
                ],
            },
            page_number=page_number,
            width_points=width_points,
        )

    def unexpected(*args, **kwargs):
        pytest.fail("Fallback Tesseract triggered after successful Surya")

    monkeypatch.setattr(ocr, "_recognize_raster", unexpected)
    with ocr.open_pdf_ocr(build_scan(hybrid=True), read_surya=surya) as recognize:
        result = recognize(1)
    assert calls == [1]
    assert [" ".join(w.text for w in p.words) for p in result.paragraphs] == [
        "Exercice de lecture",
        "Le chat dort.",
        "Exercice de lecture",
    ]

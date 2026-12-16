import ctypes

from pdf_samples import build_pdf
from pypdf import PdfReader
from pypdfium2 import PdfDocument, raw


def _document():
    return build_pdf(
        b"BT /F1 14 Tf 22 350 Td (Une ) Tj (phrase) Tj /F1 8 Tf 5 Ts (2) Tj 0 Ts ET\n"
        b"BT /F1 14 Tf 22 320 Td (Deuxieme ligne) Tj ET\n"
        b"BT /F1 14 Tf 22 290 Td (Troisieme ligne) Tj ET\n"
        b"BT /F1 14 Tf 220 350 Td (Autre colonne) Tj ET\n"
        b"BT /F1 14 Tf 220 320 Td (Autre ligne) Tj ET"
    )


def _colors(path):
    colors = []
    with PdfDocument(path) as document:
        page = document[0]
        textpage = page.get_textpage()
        for item in page.get_objects(
            filter=(raw.FPDF_PAGEOBJ_TEXT,), textpage=textpage
        ):
            rgba = [ctypes.c_uint() for _ in range(4)]
            assert raw.FPDFPageObj_GetFillColor(
                item.raw, *(ctypes.byref(v) for v in rgba)
            )
            colors.append((item.extract(), tuple(v.value for v in rgba[:3])))
    return colors


def test_color_tracks_rendered_lines_and_restarts_in_each_column(tmp_path):
    from src.adapters.pdf_line_marking import mark_rendered_lines
    from src.domain.reading import LineMarking

    source = tmp_path / "base.pdf"
    target = tmp_path / "color.pdf"
    source.write_bytes(_document())
    mark_rendered_lines(
        source,
        target,
        LineMarking(mode="color", palette=["CC0000", "0000CC"], cadence=2),
        double_a5=True,
    )
    assert _colors(target) == [
        ("Une ", (204, 0, 0)),
        ("phrase", (204, 0, 0)),
        ("2", (204, 0, 0)),
        ("Deuxieme ligne", (0, 0, 0)),
        ("Troisieme ligne", (0, 0, 204)),
        ("Autre colonne", (204, 0, 0)),
        ("Autre ligne", (0, 0, 0)),
    ]


def test_highlight_draws_one_rectangle_per_visible_line_behind_text(tmp_path):
    from src.adapters.pdf_line_marking import mark_rendered_lines
    from src.domain.reading import LineMarking

    source = tmp_path / "base.pdf"
    target = tmp_path / "highlight.pdf"
    source.write_bytes(_document())
    mark_rendered_lines(
        source,
        target,
        LineMarking(mode="highlight", palette=["FFEB77"], cadence=3),
        double_a5=False,
    )
    operations = PdfReader(target).pages[0].get_contents().operations
    rectangles = [
        (i, tuple(float(v) for v in values))
        for i, (values, op) in enumerate(operations)
        if op == b"re"
    ]
    assert len(rectangles) == 1
    index, (_, _, width, _) = rectangles[0]
    assert width > 200
    assert index < next(i for i, (_, op) in enumerate(operations) if op == b"BT")
    assert _colors(target) == _colors(source)

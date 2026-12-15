from io import BytesIO

import pytest
from docx import Document
from docx.enum.section import WD_ORIENT, WD_SECTION

from src.adapters.word import WordFormatter
from src.domain.profiles import ProfileSettings


@pytest.mark.parametrize(
    ("layout", "width", "height", "orientation"),
    [
        ("portrait", 210, 297, WD_ORIENT.PORTRAIT),
        ("landscape", 297, 210, WD_ORIENT.LANDSCAPE),
    ],
)
def test_orientation_applies_to_all_sections(
    layout, width, height, orientation, profile_settings
):
    profile = ProfileSettings(**profile_settings, page_layout=layout)
    original = Document()
    original.add_paragraph("Première section")
    original.add_section(WD_SECTION.NEW_PAGE)
    original.add_paragraph("Seconde section")
    source = BytesIO()
    original.save(source)

    outputs = [
        WordFormatter().format(source.getvalue(), profile),
        WordFormatter().format_text_pages(
            [("Première page",), ("Seconde page",)], profile
        ),
    ]
    for output in outputs:
        doc = Document(BytesIO(output))
        for section in doc.sections:
            assert section.page_width.mm == pytest.approx(width, abs=0.05)
            assert section.page_height.mm == pytest.approx(height, abs=0.05)
            assert section.orientation == orientation


def test_layout_is_saved_in_a_profile(client, profile_settings):
    response = client.post(
        "/profiles", json={**profile_settings, "page_layout": "landscape"}
    )
    assert response.status_code == 201
    url = response.headers["Location"]
    try:
        assert client.get(url).json()["page_layout"] == "landscape"
    finally:
        client.delete(url)


def test_portrait_fits_tables_from_landscape_word(profile_settings):
    from docx.shared import Mm

    source = Document()
    section = source.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    section.page_width = Mm(297)
    section.page_height = Mm(210)
    table = source.add_table(rows=1, cols=2)
    for column, cell in zip(table.columns, table.rows[0].cells, strict=True):
        column.width = cell.width = Mm(110)
        cell.text = "je pense"
    contents = BytesIO()
    source.save(contents)

    settings = ProfileSettings(**profile_settings, page_layout="portrait")
    doc = Document(BytesIO(WordFormatter().format(contents.getvalue(), settings)))
    section = doc.sections[0]
    available_width = section.page_width - section.left_margin - section.right_margin
    assert sum(c.width for c in doc.tables[0].columns) <= available_width
    assert doc.tables[0].cell(0, 1).text == "je pense"


def test_double_a5_uses_two_columns_and_fits_editable_tables(profile_settings):
    from docx.oxml.ns import qn
    from docx.shared import Mm

    from src.domain.ocr import OcrPage, OcrTable, OcrWord

    settings = ProfileSettings(**profile_settings, page_layout="double_a5")
    source_table = OcrTable(
        cells=(((OcrWord("Texte à gauche", False),), (OcrWord("42", False),)),),
        column_widths=(50, 50),
    )
    output = WordFormatter().format_text_pages(
        [OcrPage(1, (), paragraphs=(source_table,), source_label="12")], settings
    )
    doc = Document(BytesIO(output))
    section = doc.sections[0]
    columns = section._sectPr.find(qn("w:cols"))
    assert section.orientation == WD_ORIENT.LANDSCAPE
    assert section.page_width.mm == pytest.approx(297, abs=0.05)
    assert section.page_height.mm == pytest.approx(210, abs=0.05)
    assert columns.get(qn("w:num")) == "2"
    assert int(columns.get(qn("w:space"))) == 2 * section.left_margin.twips
    assert section.left_margin == section.right_margin
    assert sum(c.width for c in doc.tables[0].columns) < Mm(148.5)
    assert doc.tables[0].cell(0, 1).text == "42"
    assert "Manuel 12" in section.footer.paragraphs[0].text


def test_double_a5_fits_a_wide_native_word_table(profile_settings):
    from docx.shared import Mm

    original = Document()
    table = original.add_table(rows=1, cols=2)
    for column in table.columns:
        column.width = Mm(90)
        for cell in column.cells:
            cell.width = Mm(90)
            cell.text = "À conserver"
    source = BytesIO()
    original.save(source)

    settings = ProfileSettings(**profile_settings, page_layout="double_a5")
    doc = Document(BytesIO(WordFormatter().format(source.getvalue(), settings)))
    assert sum(c.width for c in doc.tables[0].columns) < Mm(148.5)
    assert doc.tables[0].cell(0, 1).text == "À conserver"


@pytest.mark.parametrize(
    ("layout", "size"), [("a3_portrait", (297, 420)), ("a3_landscape", (420, 297))]
)
def test_a3_reserves_space_for_a_wide_table(layout, size, profile_settings):
    from docx.shared import Mm

    from src.domain.ocr import OcrPage, OcrTable, OcrWord

    settings = ProfileSettings(**profile_settings, page_layout=layout)
    table = OcrTable(
        cells=(tuple((OcrWord(str(n), False),) for n in range(8)),),
        column_widths=(50,) * 8,
    )
    doc = Document(
        BytesIO(
            WordFormatter().format_text_pages(
                [OcrPage(1, (), paragraphs=(table,))], settings
            )
        )
    )
    section = doc.sections[0]
    assert section.page_width.mm == pytest.approx(size[0], abs=0.05)
    assert section.page_height.mm == pytest.approx(size[1], abs=0.05)
    assert sum(c.width for c in doc.tables[0].columns) > Mm(260)
    assert [c.text for c in doc.tables[0].rows[0].cells] == list(map(str, range(8)))

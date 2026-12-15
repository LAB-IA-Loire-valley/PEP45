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

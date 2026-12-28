from io import BytesIO

import pytest
from docx import Document
from docx.enum.section import WD_SECTION
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt

from src.adapters.word.formatter import WordFormatter
from src.adapters.word.word_layout import content_width
from src.domain.ocr import OcrPage, OcrTable, OcrWord
from src.domain.profiles import ProfileSettings

ROWS = (
    ("Catégorie", "Janvier", "Février", "Mars", "Avril", "Mai", "Juin", "Juillet"),
    ("Transport", "101", "102", "103", "104", "105", "106", "107"),
    ("Logement", "201", "202", "203", "204", "205", "206", "207"),
    ("Équipement", "301", "302", "303", "304", "305", "306", "307"),
)


def settings(profile_settings, **options):
    return ProfileSettings.model_validate(
        {
            **profile_settings,
            "font": "DejaVu Sans",
            "font_size": 24,
            "bold": False,
            "page_layout": "double_a5",
            **options,
        }
    )


def native_table(rows=ROWS):
    document = Document()
    document.add_paragraph("Tableau avant adaptation")
    table = document.add_table(rows=len(rows), cols=len(rows[0]))
    table.style = "Table Grid"
    for row, values in zip(table.rows, rows, strict=True):
        for cell, value in zip(row.cells, values, strict=True):
            cell.text = value
    for column in table.columns:
        column.width = Mm(28)
        for cell in column.cells:
            cell.width = column.width
    document.add_paragraph("Suite")
    return document, table


def format_word(document, profile):
    stream = BytesIO()
    document.save(stream)
    return Document(BytesIO(WordFormatter().format(stream.getvalue(), profile)))


@pytest.mark.parametrize("origin", ["docx", "pdf"])
def test_wide_table_is_split_with_the_right_headers_and_values(
    profile_settings, origin
):
    profile = settings(profile_settings, fit_tables=True, table_border_width=1.5)
    formatter = WordFormatter()
    alerts = []
    if origin == "docx":
        original, table = native_table()
        table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
        for cell in table.rows[1].cells:
            borders = OxmlElement("w:tcBorders")
            border = OxmlElement("w:right")
            border.set(qn("w:val"), "single")
            border.set(qn("w:sz"), "4")
            borders.append(border)
            cell._tc.get_or_add_tcPr().append(borders)
        output = format_word(original, profile)
    else:
        source = OcrTable(
            cells=tuple(
                tuple((OcrWord(value, False),) for value in row) for row in ROWS
            ),
            column_widths=(28,) * len(ROWS[0]),
        )
        output = Document(
            BytesIO(
                formatter.format_text_pages(
                    [OcrPage(2, (), paragraphs=(source,))],
                    profile,
                    on_review=lambda page, message: alerts.append((page, message)),
                )
            )
        )

    assert len(output.tables) > 1
    assert not list(output.comments)
    assert alerts == []
    width = content_width(output.sections[0])
    found = {}
    seen = []
    for table in output.tables:
        assert sum(column.width for column in table.columns) <= width
        assert table.rows[0]._tr.xpath("./w:trPr/w:tblHeader")
        headers = [cell.text for cell in table.rows[0].cells]
        assert headers[0] == "Catégorie"
        seen.extend(headers[1:])
        assert [row.cells[0].text for row in table.rows[1:]] == [
            row[0] for row in ROWS[1:]
        ]
        for row in table.rows[1:]:
            label = row.cells[0].text
            found.update(
                {
                    (label, header): cell.text
                    for header, cell in zip(headers[1:], row.cells[1:], strict=True)
                }
            )
        borders = table._tbl.xpath("./w:tblPr/w:tblBorders/*")
        assert {node.tag for node in borders} == {
            qn(f"w:{edge}") for edge in ("top", "bottom", "left", "right")
        }
        assert {node.get(qn("w:sz")) for node in borders} == {"12"}
        if origin == "docx":
            right = table.rows[1].cells[-1]._tc.xpath("./w:tcPr/w:tcBorders/w:right")
            assert right[0].get(qn("w:sz")) == "12"
    assert seen == list(ROWS[0][1:])
    assert found == {
        (row[0], header): value
        for row in ROWS[1:]
        for header, value in zip(ROWS[0][1:], row[1:], strict=True)
    }


def test_border_setting_works_without_recomposing_the_table(profile_settings):
    original, table = native_table()
    before = table.columns[0].width
    output = format_word(
        original, settings(profile_settings, page_layout=None, table_border_width=2)
    )
    (rendered,) = output.tables
    assert rendered.columns[0].width == before
    assert rendered.cell(1, 2).text == "102"
    assert (
        rendered._tbl.xpath("./w:tblPr/w:tblBorders/w:top")[0].get(qn("w:sz")) == "16"
    )


def test_recomposition_flags_ambiguous_headers_without_guessing(profile_settings):
    original, _ = native_table(
        (
            ("éléphant", "rhinocéros", "papillon", "hippopotame", "léopard"),
            ("jardiner", "travailler", "construire", "dessiner", "comprendre"),
        )
    )
    output = format_word(original, settings(profile_settings, fit_tables=True))
    assert len(output.tables) == 1
    assert [cell.text for cell in output.tables[0].rows[0].cells] == [
        "éléphant",
        "rhinocéros",
        "papillon",
        "hippopotame",
        "léopard",
    ]
    assert any("format plus large" in comment.text for comment in output.comments)


def test_table_cells_keep_units_together_and_can_grow_after_typography(
    profile_settings,
):
    original, table = native_table((("Mesure", "Valeur"), ("Longueur", "25 cL")))
    row = table.rows[1]
    row.height = Pt(5)
    height = row._tr.xpath("./w:trPr/w:trHeight")[0]
    height.set(qn("w:hRule"), "exact")
    paragraph = row.cells[1].paragraphs[0]
    paragraph.clear()
    paragraph.add_run("25 ")
    paragraph.add_run("cL").italic = True

    output = format_word(original, settings(profile_settings, fit_tables=True))
    row = output.tables[0].rows[1]
    runs = row.cells[1].paragraphs[0].runs
    assert row.cells[1].text == "25\u00a0cL"
    assert all(run.font.size.pt == 24 for run in runs)
    assert runs[-1].italic is True
    assert row._tr.xpath("./w:trPr/w:trHeight")[0].get(qn("w:hRule")) == "atLeast"


def test_fit_measures_fonts_applied_to_the_cells(profile_settings, monkeypatch):
    from src.adapters.word import word_tables

    original, _ = native_table((("Mesure", "Valeur"), ("Hauteur", "14»")))
    calls = []
    width = word_tables._cell_width

    def measure(cell, *args):
        calls.extend(
            run.font.size.pt if run.font.size else None
            for p in cell.paragraphs
            for run in p.runs
        )
        return width(cell, *args)

    monkeypatch.setattr(word_tables, "_cell_width", measure)
    format_word(original, settings(profile_settings, fit_tables=True))
    assert calls and set(calls) == {24}


def test_merged_cells_are_kept_when_the_table_cannot_be_split(profile_settings):
    original, table = native_table()
    top = table.cell(0, 0).merge(table.cell(0, 1))
    top.text = "Deux colonnes liées"
    output = format_word(original, settings(profile_settings, fit_tables=True))
    assert len(output.tables) == 1
    assert output.tables[0].cell(0, 0).text == "Deux colonnes liées"
    assert output.tables[0].cell(0, 0)._tc is output.tables[0].cell(0, 1)._tc
    assert any("Tableau" in comment.text for comment in output.comments)


def test_merged_header_uses_the_combined_width_of_its_columns(profile_settings):
    original, table = native_table((("", ""), ("Taille", "25 cL"), ("Masse", "145 kg")))
    heading = table.cell(0, 0).merge(table.cell(0, 1))
    heading.text = "Hippopotame"
    output = format_word(original, settings(profile_settings, fit_tables=True))
    (table,) = output.tables
    assert not list(output.comments)
    assert table.cell(0, 0).width == sum(column.width for column in table.columns)
    assert table.cell(0, 0).text == "Hippopotame"


def test_native_table_is_fitted_to_its_own_section(profile_settings):
    original, table = native_table((("Catégorie", "Total"), ("Livres", "12")))
    for column in table.columns:
        column.width = Mm(55)
    narrow_section = original.add_section(WD_SECTION.NEW_PAGE)
    narrow_section.left_margin = narrow_section.right_margin = Mm(65)
    original.add_paragraph("Section avec marges étroites")
    output = format_word(
        original, settings(profile_settings, fit_tables=True, page_layout="portrait")
    )
    assert sum(column.width.mm for column in output.tables[0].columns) == pytest.approx(
        110, abs=0.1
    )

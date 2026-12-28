from io import BytesIO

from docx import Document

from src.adapters.word.formatter import WordFormatter
from src.adapters.word.table_layout import detect_grids, reconstruct_tables
from src.domain.ocr import OcrPage, OcrWord, SourceBox
from src.domain.profiles import ProfileSettings


def test_vector_rules_form_an_editable_table_with_cells_in_the_right_order(
    profile_settings,
):
    rules = (
        [SourceBox(x, 100, x + 3, 340) for x in (100, 300, 650)]
        + [SourceBox(100, y, 303, y + 3) for y in (100, 180, 260, 340)]
        + [SourceBox(300, y, 653, y + 3) for y in (100, 180, 260, 340)]
    )
    cells = (("Sujet", "Verbe"), ("Chat", "dort"), ("Oiseau", "vole"))
    lines = tuple(
        (OcrWord(text, False, SourceBox(x, y, x + 58, y + 23)),)
        for (_, row), y in zip(enumerate(cells), (125, 205, 285), strict=True)
        for text, x in zip(row, (122, 318), strict=True)
    )
    (grid,) = detect_grids(rules, page_width=900)
    assert len(grid.columns) == 3
    blocks = reconstruct_tables(lines, (grid,), page_width=900)
    assert blocks is not None
    exported = WordFormatter().format_text_pages(
        [OcrPage(1, lines, paragraphs=blocks)],
        ProfileSettings(**profile_settings),
    )
    (table,) = Document(BytesIO(exported)).tables
    assert [tuple(cell.text for cell in row.cells) for row in table.rows] == list(cells)


def test_ruled_writing_lines_alone_do_not_become_a_table():
    assert not detect_grids(
        [SourceBox(100, y, 700, y + 3) for y in (100, 180, 260, 340)],
        page_width=900,
    )


def test_repeated_horizontal_junctions_recover_an_unmarked_column_divider():
    rows = (100, 145, 190, 235, 280, 325)
    outer = [SourceBox(x, 100, x + 3, 325) for x in (100, 700)]
    joined = [SourceBox(100, y, 400, y + 3) for y in rows] + [
        SourceBox(399, y, 703, y + 3) for y in rows
    ]

    (grid,) = detect_grids(outer + joined, page_width=900)
    assert grid.columns == (101, 399, 701)
    assert len(grid.rows) == 6
    assert not detect_grids(
        outer + [SourceBox(100, y, 703, y + 3) for y in rows], page_width=900
    )
    sentences = tuple(
        (
            OcrWord("Nous jouons", False, SourceBox(295, y + 8, 395, y + 24)),
            OcrWord("ensemble.", False, SourceBox(406, y + 8, 510, y + 24)),
        )
        for y in rows[:-1]
    )
    assert reconstruct_tables(sentences, (grid,), page_width=900) is None

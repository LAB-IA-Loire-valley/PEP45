import shutil
from io import BytesIO

import pytest
from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pdf_samples import build_pdf
from pypdf import PdfReader, PdfWriter
from pypdf.generic import Destination, Fit, TextStringObject

from src.adapters.pdf.pdf_tables import (
    RenderedWord,
    check_table_render,
)


def marked_pdf(tmp_path, streams, marks):
    writer = PdfWriter(clone_from=BytesIO(build_pdf(*streams)))
    for name, page, x, y in marks:
        destination = Destination(
            name, writer.pages[page].indirect_reference, Fit.xyz(x, y, None)
        )
        writer.add_named_destination_array(
            TextStringObject(name), destination.dest_array
        )
    result = tmp_path / "tableau.pdf"
    writer.write(result)
    return result


def test_reports_real_word_break_and_missing_text_in_rendered_cells(tmp_path):
    result = marked_pdf(
        tmp_path,
        (
            b"BT /F1 14 Tf 50 340 Td (hippo) Tj 0 -20 Td (potame) Tj ET\n"
            b"BT /F1 14 Tf 50 270 Td (25 cL) Tj ET\n"
            b"BT /F1 14 Tf 50 220 Td (25) Tj ET",
        ),
        [
            ("PEPTableWordA", 0, 50, 350),
            ("PEPTableWordB", 0, 96, 330),
            ("PEPTableWordC", 0, 50, 280),
            ("PEPTableWordD", 0, 83, 280),
            ("PEPTableWordE", 0, 50, 230),
            ("PEPTableWordF", 0, 83, 230),
        ],
    )
    words = (
        RenderedWord("PEPTableWordA", "PEPTableWordB", "hippopotame", 14, 1, False),
        RenderedWord("PEPTableWordC", "PEPTableWordD", "25\u00a0cL", 14, 1, False),
        RenderedWord("PEPTableWordE", "PEPTableWordF", "25\u00a0cL", 14, 2, False),
    )
    alerts = check_table_render(result, words)
    assert len(alerts[1]) == 2
    assert any("hippopotame" in item and "coupé" in item for item in alerts[1])
    assert any("25" in item and "incomplet" in item for item in alerts[1])


def test_checks_repeated_header_on_the_continuation_sheet(tmp_path):
    result = marked_pdf(
        tmp_path,
        (
            b"BT /F1 14 Tf 50 340 Td (Mesure) Tj 0 -20 Td (12) Tj ET",
            b"BT /F1 14 Tf 50 340 Td (15) Tj ET",
        ),
        [
            ("PEPTableWordA", 0, 50, 350),
            ("PEPTableWordB", 0, 97, 350),
            ("PEPTableWordC", 0, 50, 330),
            ("PEPTableWordD", 0, 66, 330),
            ("PEPTableWordE", 1, 50, 350),
            ("PEPTableWordF", 1, 66, 350),
        ],
    )
    words = (
        RenderedWord("PEPTableWordA", "PEPTableWordB", "Mesure", 14, 1, True),
        RenderedWord("PEPTableWordC", "PEPTableWordD", "12", 14, 1, False),
        RenderedWord("PEPTableWordE", "PEPTableWordF", "15", 14, 1, False),
    )
    alerts = check_table_render(result, words)
    assert 1 not in alerts
    assert any("en-tête" in item and "Mesure" in item for item in alerts[2])


def test_word_check_accounts_for_line_spacing_before_flagging_punctuation(tmp_path):
    result = marked_pdf(
        tmp_path,
        (b"BT /F1 14 Tf 50 320 Td (verbe.) Tj ET",),
        [("PEPTableWordA", 0, 50, 340), ("PEPTableWordB", 0, 89, 340)],
    )
    word = RenderedWord(
        "PEPTableWordA", "PEPTableWordB", "verbe.", 14, 1, False, depth=23
    )
    assert check_table_render(result, (word,)) == {}


def test_missing_bookmarks_do_not_turn_visible_words_into_render_errors(tmp_path):
    result = marked_pdf(
        tmp_path,
        (b"BT /F1 14 Tf 50 320 Td (Mesure 25) Tj ET",),
        [("PEPTableWordA", 0, 50, 340)],
    )
    words = (
        RenderedWord("PEPTableWordA", "PEPTableWordB", "Mesure", 14, 1, True),
        RenderedWord("PEPTableWordC", "PEPTableWordD", "25", 14, 1, False),
    )
    alerts = check_table_render(result, words)
    assert set(alerts) == {0}
    assert len(alerts[0]) == 1
    assert "Contrôle des tableaux indisponible" in alerts[0][0]
    assert "signets" in alerts[0][0].casefold()


def test_small_vertical_offset_of_a_bookmark_does_not_hide_the_text(tmp_path):
    result = marked_pdf(
        tmp_path,
        (b"BT /F1 14 Tf 50 320 Td (Mesure) Tj ET",),
        [("PEPTableWordA", 0, 50, 319.1), ("PEPTableWordB", 0, 99, 319.1)],
    )
    word = RenderedWord("PEPTableWordA", "PEPTableWordB", "Mesure", 14, 1, False)
    assert check_table_render(result, (word,)) == {}


def test_table_word_ending_with_a_reading_link_keeps_both_pdf_positions(tmp_path):
    if not shutil.which("libreoffice"):
        pytest.skip("Le rendu des signets nécessite LibreOffice.")
    from src.adapters.review.document import _convert_word

    doc = Document()
    p = doc.add_table(rows=1, cols=1).cell(0, 0).paragraphs[0]
    link = OxmlElement("w:hyperlink")
    link.set(
        qn("r:id"),
        doc.part.relate_to(
            "https://example.invalid/arc", RT.HYPERLINK, is_external=True
        ),
    )
    p.add_run("ma")
    link.append(p.add_run("ison")._r)
    p._p.append(link)
    source = tmp_path / "table.docx"
    doc.save(source)
    pdf, _, words, _ = _convert_word(
        source,
        tmp_path / "render",
        shutil.which("libreoffice"),
        arcs=False,
        inspect_tables=True,
        named_marks=True,
        protect_ink=False,
        preserve_source=False,
    )
    assert len(words) == 1
    names = {key.lstrip("/") for key in PdfReader(pdf).named_destinations}
    assert {words[0].start, words[0].end} <= names
    assert check_table_render(pdf, words) == {}

from pypdf import PdfReader, PdfWriter
from pypdf.annotations import Link
from pypdf.generic import DecodedStreamObject, NameObject

from src.adapters.word.word_arcs import ARC_LINK


def test_arcs_use_final_link_rectangles_in_both_columns(tmp_path):
    from src.adapters.pdf.pdf_reading_arcs import draw_reading_arcs

    source = tmp_path / "rendered.pdf"
    output = tmp_path / "ready.pdf"
    writer = PdfWriter()
    source_page = writer.add_blank_page(842, 595)
    original_content = DecodedStreamObject()
    original_content.set_data(b"q 10 20 30 40 re f Q")
    source_page[NameObject("/Contents")] = original_content
    arc_uri = ARC_LINK + "PEPArc_226655_1"
    for box, uri in [
        ((36, 490, 60, 512), arc_uri),
        ((460, 420, 503, 442), arc_uri),
        ((36, 350, 60, 370), "https://example.org/"),
    ]:
        writer.add_annotation(0, Link(rect=box, url=uri))
    writer.write(source)

    count, positioned = draw_reading_arcs(source, output, {arc_uri: "226655"})
    page = PdfReader(output).pages[0]
    assert count == 2
    assert positioned == 1
    assert list(page.mediabox) == [0, 0, 842, 595]
    assert len(page["/Annots"]) == 1
    assert page["/Annots"][0].get_object()["/A"]["/URI"] == "https://example.org/"
    ops = page.get_contents().operations
    move_to = [
        tuple(float(n) for n in values) for values, command in ops if command == b"m"
    ]
    assert move_to == [(37, 489.25), (461, 419.25)]
    assert len([command for _, command in ops if command == b"c"]) == 2
    assert ([10, 20, 30, 40], b"re") in ops

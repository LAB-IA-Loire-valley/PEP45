"""Store syllable ranges in Word and expose them to the PDF renderer."""

import re
from io import BytesIO
from itertools import count

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

ARC_PREFIX = "PEPArc_"
ARC_LINK = "https://pep45.invalid/reading-arc/"
_BOOKMARK = re.compile(r"PEPArc_([0-9A-Fa-f]{6})_([0-9]+)\Z")


def arc_bookmark_ids(document):
    present = document.element.xpath(".//w:bookmarkStart/@w:id")
    return count(
        max((int(value) for value in present if value.isdecimal()), default=-1) + 1
    )


def mark_arc(first, last, identifier, color):
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(identifier))
    start.set(qn("w:name"), f"{ARC_PREFIX}{color}_{identifier}")
    end = OxmlElement("w:bookmarkEnd")
    end.set(qn("w:id"), str(identifier))
    first._r.addprevious(start)
    last._r.addnext(end)


def document_for_arc_render(path):
    """Use transient hyperlinks so the renderer reports final text rectangles."""
    document = Document(path)
    markers = {}
    for start in document.element.xpath(".//w:bookmarkStart"):
        name = start.get(qn("w:name"), "")
        match = _BOOKMARK.fullmatch(name)
        if match is None:
            continue
        identifier = start.get(qn("w:id"))
        end = start.getnext()
        runs = []
        while end is not None and end.tag == qn("w:r"):
            runs.append(end)
            end = end.getnext()
        if (
            not runs
            or end is None
            or end.tag != qn("w:bookmarkEnd")
            or end.get(qn("w:id")) != identifier
        ):
            continue
        uri = ARC_LINK + name
        link = OxmlElement("w:hyperlink")
        link.set(
            qn("r:id"), document.part.relate_to(uri, RT.HYPERLINK, is_external=True)
        )
        start.addnext(link)
        for run in runs:
            # LibreOffice applies its default hyperlink formatting to unstyled text.
            # A normal character style keeps the original character properties.
            props = run.get_or_add_rPr()
            if props.rStyle is None:
                props.get_or_add_rStyle().val = "DefaultParagraphFont"
            link.append(run)
        markers[uri] = match[1]
    if not markers:
        return None, markers
    output = BytesIO()
    document.save(output)
    return output.getvalue(), markers


def clear_arc_marks(document):
    """Discard generated annotations when applying a profile to an earlier Word export."""
    root = document.element
    marker_ids = set()
    for start in root.xpath(".//w:bookmarkStart"):
        if _BOOKMARK.fullmatch(start.get(qn("w:name"), "")):
            marker_ids.add(start.get(qn("w:id")))
            start.getparent().remove(start)
    if marker_ids:
        for end in root.xpath(".//w:bookmarkEnd"):
            if end.get(qn("w:id")) in marker_ids:
                end.getparent().remove(end)
    for drawing in root.xpath(
        './/w:drawing[wp:anchor/wp:docPr/@descr="Arc syllabique"]'
    ):
        run = drawing.getparent()
        run.remove(drawing)
        if run.tag == qn("w:r") and all(child.tag == qn("w:rPr") for child in run):
            run.getparent().remove(run)

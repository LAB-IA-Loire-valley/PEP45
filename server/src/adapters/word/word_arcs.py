"""Store syllable ranges in Word and expose them to the PDF renderer."""

import re
import unicodedata
from copy import deepcopy
from io import BytesIO
from itertools import count

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.text.run import Run

ARC_PREFIX = "PEPArc_"
ARC_LINK = "https://pep45.invalid/reading-arc/"
_BOOKMARK = re.compile(r"PEPArc_([0-9A-Fa-f]{6})_([0-9]+)\Z")
_PAGINATION_END = re.compile(r"(?:PepSrc\d+|PepEx\d+P\d+N\d+Q\d+)E")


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
    paragraphs_with_arcs = set()
    for start in document.element.xpath(".//w:bookmarkStart"):
        name = start.get(qn("w:name"), "")
        match = _BOOKMARK.fullmatch(name)
        if match is None:
            continue
        identifier = start.get(qn("w:id"))
        end = start.getnext()
        runs = []
        while end is not None:
            if end.tag == qn("w:r"):
                runs.append(end)
            elif (
                end.tag not in (qn("w:bookmarkStart"), qn("w:bookmarkEnd"))
                or end.get(qn("w:id")) == identifier
            ):
                break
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
        paragraphs_with_arcs.add(start.getparent())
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
    _keep_terminal_destinations(paragraphs_with_arcs, document, markers)
    output = BytesIO()
    document.save(output)
    return output.getvalue(), markers


def _keep_terminal_destinations(paragraphs, document, markers):
    # Writer can omit the empty end destination of a paragraph containing arcs.
    # Bind it to the last printed character in the temporary document.
    for boundary in [
        node
        for paragraph in paragraphs
        for node in paragraph.findall(qn("w:bookmarkStart"))
    ]:
        if not _PAGINATION_END.fullmatch(boundary.get(qn("w:name"), "")):
            continue
        end = boundary.getnext()
        if (
            end is None
            or end.tag != qn("w:bookmarkEnd")
            or end.get(qn("w:id")) != boundary.get(qn("w:id"))
        ):
            continue
        link = boundary.getprevious()
        while link is not None and link.tag in (
            qn("w:bookmarkStart"),
            qn("w:bookmarkEnd"),
        ):
            link = link.getprevious()
        if link is None:
            continue
        if link.tag == qn("w:hyperlink"):
            relation = document.part.rels.get(link.get(qn("r:id")))
            if (
                not relation
                or not relation.is_external
                or relation.target_ref not in markers
            ):
                continue
            runs = link.findall(qn("w:r"))
            run = runs[-1] if runs else None
        elif link.tag == qn("w:r"):
            run = link
        else:
            continue
        if run is None or any(
            child.tag not in (qn("w:rPr"), qn("w:t")) for child in run
        ):
            continue
        tail = Run(run, document)
        text = tail.text
        if not text.strip():
            continue
        offset = len(text.rstrip()) - 1
        while offset > 0 and unicodedata.combining(text[offset]):
            offset -= 1
        if offset:
            last_char = deepcopy(tail._r)
            tail._r.addnext(last_char)
            tail.text = text[:offset]
            Run(last_char, document).text = text[offset:]
        else:
            last_char = tail._r
        last_char.addprevious(boundary)
        last_char.addnext(end)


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

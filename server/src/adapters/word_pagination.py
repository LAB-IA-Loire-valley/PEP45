"""Carry physical PDF source pages through Word and its rendered PDF."""

import re
from itertools import count

from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from pypdf import PdfReader

SOURCE_MARK = re.compile(r"PepSrc(\d+)([BE])")


def bookmark_ids(document):
    present = document.element.xpath(".//w:bookmarkStart/@w:id")
    return count(
        max((int(value) for value in present if value.isdecimal()), default=-1) + 1
    )


def edge_paragraphs(element, *, end):
    if element.tag == qn("w:p"):
        return [element]
    return element.tr_lst[-1 if end else 0].xpath("./w:tc/w:p")


def mark_boundary(paragraph, name, identifier, *, end):
    start = OxmlElement("w:bookmarkStart")
    start.set(qn("w:id"), str(identifier))
    start.set(qn("w:name"), name)
    stop = OxmlElement("w:bookmarkEnd")
    stop.set(qn("w:id"), str(identifier))
    if end:
        paragraph.append(start)
    else:
        paragraph.insert(int(paragraph.pPr is not None), start)
    start.addnext(stop)


def mark_source_pages(document, bounds, replacements):
    identifiers = bookmark_ids(document)
    for number, first, last in bounds:
        first = replacements.get(first, (first,))[0]
        last = replacements.get(last, (last,))[-1]
        mark_boundary(
            edge_paragraphs(first, end=False)[0],
            f"PepSrc{number}B",
            next(identifiers),
            end=False,
        )
        mark_boundary(
            edge_paragraphs(last, end=True)[-1],
            f"PepSrc{number}E",
            next(identifiers),
            end=True,
        )


def source_page_numbers(document):
    return tuple(
        int(match[1])
        for name in document.element.body.xpath(".//w:bookmarkStart/@w:name")
        if (match := SOURCE_MARK.fullmatch(name)) and match[2] == "B"
    )


def rendered_source_pages(pdf_path, numbers):
    with PdfReader(pdf_path) as reader:
        destinations = {
            key.lstrip("/"): value for key, value in reader.named_destinations.items()
        }
        pages = {}
        for number in numbers:
            start = destinations.get(f"PepSrc{number}B")
            end = destinations.get(f"PepSrc{number}E")
            if start is None or end is None:
                continue
            first = reader.get_destination_page_number(start)
            last = reader.get_destination_page_number(end)
            if 0 <= first <= last < len(reader.pages):
                pages[number] = list(range(first + 1, last + 2))
        return pages

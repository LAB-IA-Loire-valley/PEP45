"""Export editable Word content as a DTBook 2005-3 document or illustrated archive."""

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from docx.oxml.ns import qn
from docx.table import Table
from lxml import etree

from src.adapters.dtbook.reader import _IMAGE_LIMIT, _XML_LIMIT, DTBOOK_NAMESPACE
from src.adapters.word.formatter import (
    MAX_ARCHIVE_ENTRIES,
    MAX_EXPANDED_BYTES,
    SECTION_STYLE,
    TITLE_STYLE,
    DocumentTooLarge,
)
from src.adapters.word.word_content import Picture, paragraph_parts, table_cells

DOCTYPE = '<!DOCTYPE dtbook PUBLIC "-//NISO//DTD dtbook 2005-3//EN" "http://www.daisy.org/z3986/2005/dtbook-2005-3.dtd">'


def _text(node, text):
    if len(node):
        node[-1].tail = (node[-1].tail or "") + text
    else:
        node.text = (node.text or "") + text


def _paragraph(node, paragraph, images):
    for run, part in paragraph_parts(paragraph):
        if isinstance(part, Picture):
            if len(part.data) > _IMAGE_LIMIT:
                raise DocumentTooLarge("Une image dépasse la limite DTBook de 25 Mio.")
            name = images.setdefault(
                part.data, f"images/image-{len(images) + 1}.{part.extension}"
            )
            etree.SubElement(node, "img", src=name, alt=part.alt)
            continue
        target = node
        for enabled, tag in (
            (run.bold, "strong"),
            (run.italic, "em"),
            (run.font.superscript, "sup"),
            (run.font.subscript, "sub"),
        ):
            if enabled:
                target = etree.SubElement(target, tag)
        for index, line in enumerate(part.split("\n")):
            if index:
                etree.SubElement(target, "br")
            _text(target, line)


def _table(level, table, images, caption):
    node = etree.SubElement(level, "table")
    if caption is not None:
        _paragraph(etree.SubElement(node, "caption"), caption, images)
    rows = [etree.SubElement(node, "tr") for _ in table.rows]
    for y, _, cell, height, width in table_cells(table):
        header = table.rows[y]._tr.find(".//" + qn("w:tblHeader")) is not None
        entry = etree.SubElement(rows[y], "th" if header else "td")
        if height > 1:
            entry.set("rowspan", str(height))
        if width > 1:
            entry.set("colspan", str(width))
        for paragraph in cell.paragraphs:
            _paragraph(etree.SubElement(entry, "p"), paragraph, images)


def export_dtbook(document) -> tuple[str, bytes]:
    root = etree.Element("dtbook", nsmap={None: DTBOOK_NAMESPACE}, version="2005-3")
    root.set("{http://www.w3.org/XML/1998/namespace}lang", "fr")
    head = etree.SubElement(root, "head")
    title = document.core_properties.title
    if title:
        etree.SubElement(head, "meta", name="dc:Title", content=title)
    book = etree.SubElement(root, "book")
    body = etree.SubElement(book, "bodymatter")
    level = etree.SubElement(body, "level")
    images = {}
    blocks = list(document.iter_inner_content())
    caption = None
    for index, block in enumerate(blocks):
        if isinstance(block, Table):
            _table(level, block, images, caption)
            caption = None
            continue
        if not block.text and not block._p.xpath(".//w:drawing"):
            continue
        if (
            block.style.name == "Caption"
            and index + 1 < len(blocks)
            and isinstance(blocks[index + 1], Table)
        ):
            caption = block
            continue
        heading = block.style.name.startswith("Heading ") or block.style.name in (
            "Title",
            TITLE_STYLE,
            SECTION_STYLE,
        )
        if heading and len(level):
            level = etree.SubElement(body, "level")
        _paragraph(etree.SubElement(level, "hd" if heading else "p"), block, images)
    for section in body:
        if not len(section) or section[-1].tag == "hd":
            etree.SubElement(section, "p")
    xml = etree.tostring(root, encoding="utf-8", xml_declaration=True, doctype=DOCTYPE)
    if len(xml) > _XML_LIMIT:
        raise DocumentTooLarge("Le XML DTBook dépasse 25 Mio.")
    if not images:
        return "xml", xml
    if (
        len(images) >= MAX_ARCHIVE_ENTRIES
        or len(xml) + sum(map(len, images)) > MAX_EXPANDED_BYTES
    ):
        raise DocumentTooLarge(
            "L’archive DTBook dépasse la taille autorisée à l’import."
        )
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("livre.xml", xml)
        for data, name in images.items():
            archive.writestr(name, data)
    return "zip", output.getvalue()

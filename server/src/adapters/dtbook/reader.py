"""Import the BnF's DTBook pivot format into the editable document pipeline."""

import posixpath
import re
from collections.abc import Callable
from dataclasses import dataclass
from io import BytesIO
from urllib.parse import unquote, urlsplit
from zipfile import BadZipFile, ZipFile, is_zipfile

from docx import Document
from docx.enum.text import WD_BREAK
from docx.image.exceptions import (
    InvalidImageStreamError,
    UnexpectedEndOfFileError,
    UnrecognizedImageError,
)
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm
from lxml import etree
from PIL import Image, UnidentifiedImageError

from src.adapters.word.formatter import (
    MAX_ARCHIVE_ENTRIES,
    MAX_EXPANDED_BYTES,
    DocumentTooLarge,
    InvalidDocument,
)

DTBOOK_NAMESPACE = "http://www.daisy.org/z3986/2005/dtbook/"
_XML_LIMIT = 25 * 1024 * 1024
_IMAGE_LIMIT = 25 * 1024 * 1024
_XML_SPACE = re.compile(r"[\t\n\r ]+")
_CONTAINER = {
    "book",
    "frontmatter",
    "bodymatter",
    "rearmatter",
    "level",
    "imggroup",
    "div",
    "sidebar",
    "note",
} | {f"level{i}" for i in range(1, 7)}
_PARAGRAPH = {
    "p",
    "blockquote",
    "caption",
    "prodnote",
    "docauthor",
    "line",
    "byline",
    "bridgehead",
    "address",
    "hd",
}
_HEADINGS = {f"h{i}": f"Heading {i}" for i in range(1, 7)} | {"doctitle": "Heading 1"}


@dataclass(frozen=True)
class DtbookImage:
    element: etree._Element
    blob: bytes
    width_points: float


@dataclass(frozen=True)
class _Assets:
    load: Callable[[str], bytes]
    images: list[DtbookImage] | None


def _name(node):
    return etree.QName(node).localname


def _parse(data):
    if len(data) > _XML_LIMIT:
        raise DocumentTooLarge("Le XML DTBook dépasse 25 Mio.")
    parser = etree.XMLParser(
        resolve_entities=False,
        load_dtd=False,
        no_network=True,
        remove_comments=True,
        remove_pis=True,
    )
    try:
        root = etree.fromstring(data, parser)
    except etree.XMLSyntaxError as error:
        raise InvalidDocument("Le document XML est illisible.") from error
    name = etree.QName(root)
    if name.localname != "dtbook" or name.namespace not in (None, DTBOOK_NAMESPACE):
        raise InvalidDocument("Ce XML ne correspond pas au format DTBook.")
    if root.get("version") not in (None, "2005-3"):
        raise InvalidDocument("La version XML attendue est DTBook 2005-3.")
    if any(isinstance(node, etree._Entity) for node in root.iter()):
        raise InvalidDocument(
            "Le DTBook contient des entités XML à convertir en caractères."
        )
    book = next((node for node in root if _name(node) == "book"), None)
    if book is None:
        raise InvalidDocument("Le DTBook ne contient pas de livre.")
    return book


def _image(paragraph, node, asset):
    if asset is None:
        raise InvalidDocument(
            "Joignez le fichier XML et ses images dans une archive ZIP."
        )
    alt = node.get("alt", "")
    data = asset.load(node.get("src", ""))
    try:
        with Image.open(BytesIO(data)) as picture:
            if picture.width * picture.height > 32_000_000:
                raise DocumentTooLarge(
                    "Une image du DTBook dépasse 32 millions de pixels."
                )
            width = Mm(min(150, picture.width * 25.4 / 96))
            picture.verify()
        shape = paragraph.add_run().add_picture(BytesIO(data), width=width)
    except DocumentTooLarge:
        raise
    except (
        OSError,
        ValueError,
        UnidentifiedImageError,
        Image.DecompressionBombError,
        InvalidImageStreamError,
        UnexpectedEndOfFileError,
        UnrecognizedImageError,
    ) as error:
        raise InvalidDocument(
            "Le DTBook contient une image illisible ou incompatible."
        ) from error
    if alt:
        shape._inline.docPr.set("descr", alt)
    if asset.images is not None:
        embed = shape._inline.graphic.graphicData.pic.blipFill.blip.embed
        asset.images.append(
            DtbookImage(node, paragraph.part.related_parts[embed].blob, width.pt)
        )


def _inline(paragraph, node, asset, *, bold=False, italic=False):
    def add(text):
        if text:
            run = paragraph.add_run(_XML_SPACE.sub(" ", text))
            if bold:
                run.bold = True
            if italic:
                run.italic = True

    add(node.text)
    for child in node:
        name = _name(child)
        if name == "img":
            _image(paragraph, child, asset)
        elif name == "br":
            paragraph.add_run().add_break(WD_BREAK.LINE)
        elif name in ("p", "li", "line"):
            if paragraph.text.strip():
                paragraph.add_run().add_break(WD_BREAK.LINE)
            _inline(paragraph, child, asset, bold=bold, italic=italic)
        elif name == "pagenum":
            add(f" [{''.join(child.itertext()).strip()}] ")
        elif name == "math":
            raise InvalidDocument(
                "Le DTBook contient une formule MathML. Importez la version PDF pour garder sa mise en page."
            )
        elif name in ("sup", "sub"):
            start = len(paragraph.runs)
            _inline(paragraph, child, asset, bold=bold, italic=italic)
            for run in paragraph.runs[start:]:
                if name == "sup":
                    run.font.superscript = True
                else:
                    run.font.subscript = True
        else:
            _inline(
                paragraph,
                child,
                asset,
                bold=bold or name in ("strong", "b"),
                italic=italic or name in ("em", "i"),
            )
        add(child.tail)


def _table(document, node, asset):
    rows = [
        row
        for child in node
        for row in (
            list(child) if _name(child) in ("thead", "tbody", "tfoot") else [child]
        )
        if _name(row) == "tr"
    ]
    for child in node:
        if _name(child) == "caption":
            caption = document.add_paragraph(style="Caption")
            if rows:
                caption.paragraph_format.keep_with_next = True
            _inline(caption, child, asset)
    if not rows:
        return
    occupied = set()
    cells = []
    width = 0
    for y, row in enumerate(rows):
        x = 0
        for cell in row:
            if _name(cell) not in ("th", "td"):
                continue
            while (y, x) in occupied:
                x += 1
            try:
                rows_used = int(cell.get("rowspan", "1"))
                columns_used = int(cell.get("colspan", "1"))
            except ValueError as error:
                raise InvalidDocument(
                    "Un tableau du DTBook a des fusions invalides."
                ) from error
            end_y, end_x = y + rows_used, x + columns_used
            if rows_used < 1 or columns_used < 1 or end_y > len(rows) or end_x > 100:
                raise InvalidDocument("Un tableau du DTBook a des fusions invalides.")
            merged = {(iy, ix) for iy in range(y, end_y) for ix in range(x, end_x)}
            if occupied & merged:
                raise InvalidDocument(
                    "Des cellules fusionnées se chevauchent dans un tableau du DTBook."
                )
            occupied.update(merged)
            cells.append((y, x, end_y - 1, end_x - 1, cell))
            x = end_x
            width = max(width, x)
    if not width:
        return
    if width * len(rows) > 20_000:
        raise DocumentTooLarge("Un tableau du DTBook dépasse 20 000 cellules.")
    table = document.add_table(rows=len(rows), cols=width, style="Table Grid")
    for y, x, end_y, end_x, node in cells:
        cell = table.cell(y, x)
        if (end_y, end_x) != (y, x):
            cell = cell.merge(table.cell(end_y, end_x))
        _inline(cell.paragraphs[0], node, asset, bold=_name(node) == "th")
    for i, row in enumerate(rows):
        if any(_name(cell) == "td" for cell in row):
            break
        header = OxmlElement("w:tblHeader")
        header.set(qn("w:val"), "1")
        table.rows[i]._tr.get_or_add_trPr().append(header)


def _block(document, node, asset):
    name = _name(node)
    if name in _CONTAINER:
        if node.text and node.text.strip():
            document.add_paragraph(node.text.strip())
        for child in node:
            _block(document, child, asset)
            if child.tail and child.tail.strip():
                document.add_paragraph(child.tail.strip())
    elif name in _HEADINGS or name in _PARAGRAPH:
        style = _HEADINGS.get(
            name, "Caption" if name in ("caption", "prodnote") else "Normal"
        )
        _inline(document.add_paragraph(style=style), node, asset)
    elif name == "pagenum":
        document.add_paragraph(
            "Page source " + "".join(node.itertext()).strip(), style="Caption"
        )
    elif name == "img":
        _image(document.add_paragraph(), node, asset)
    elif name == "list":
        style = "List Number" if node.get("type") == "ol" else "List Bullet"
        for child in node:
            if _name(child) == "li":
                _inline(document.add_paragraph(style=style), child, asset)
            else:
                _block(document, child, asset)
    elif name == "table":
        _table(document, node, asset)
    elif name == "math":
        raise InvalidDocument(
            "Le DTBook contient une formule MathML. Importez la version PDF pour garder sa mise en page."
        )
    else:
        _inline(document.add_paragraph(), node, asset)


def _convert(book, asset: _Assets | None = None):
    document = Document()
    _block(document, book, asset)
    if not (document.paragraphs or document.tables):
        raise InvalidDocument("Le DTBook ne contient aucun passage adaptable.")
    return document


def read_dtbook(source: bytes, *, images: list[DtbookImage] | None = None):
    buffer = BytesIO(source)
    if not is_zipfile(buffer):
        return _convert(_parse(source))
    try:
        with ZipFile(buffer) as archive:
            entries = archive.infolist()
            if (
                len(entries) > MAX_ARCHIVE_ENTRIES
                or sum(entry.file_size for entry in entries) > MAX_EXPANDED_BYTES
            ):
                raise DocumentTooLarge(
                    "Le contenu de l’archive DTBook est trop volumineux."
                )
            members = {entry.filename: entry for entry in entries if not entry.is_dir()}
            if len(members) != sum(not entry.is_dir() for entry in entries):
                raise InvalidDocument(
                    "L’archive DTBook contient des noms de fichiers dupliqués."
                )
            xml_members = {
                name: info
                for name, info in members.items()
                if name.lower().endswith(".xml")
            }
            candidates = []
            for name, info in xml_members.items():
                if info.file_size > _XML_LIMIT:
                    raise DocumentTooLarge("Le XML de l’archive DTBook dépasse 25 Mio.")
                try:
                    candidates.append((name, _parse(archive.read(info))))
                except InvalidDocument:
                    if len(xml_members) == 1:
                        raise
            if len(candidates) != 1:
                raise InvalidDocument(
                    "Joignez une archive ZIP contenant un seul livre XML DTBook 2005-3."
                )
            name, book = candidates[0]

            def asset(reference):
                url = urlsplit(reference)
                reference_path = unquote(url.path)
                normalized = posixpath.normpath(
                    posixpath.join(posixpath.dirname(name), reference_path)
                )
                if (
                    url.scheme
                    or url.netloc
                    or not reference_path
                    or "\\" in reference_path
                    or normalized.startswith(("/", "../"))
                ):
                    raise InvalidDocument(
                        "Le DTBook doit référencer des images incluses dans son archive ZIP."
                    )
                info = members.get(normalized)
                if info is None:
                    filename = "".join(
                        c for c in posixpath.basename(normalized) if c.isprintable()
                    )[:160]
                    raise InvalidDocument(
                        f"L’image « {filename} » manque dans l’archive ZIP."
                    )
                if info.file_size > _IMAGE_LIMIT:
                    raise DocumentTooLarge("Une image du DTBook dépasse 25 Mio.")
                return archive.read(info)

            return _convert(book, _Assets(asset, images))
    except (BadZipFile, RuntimeError, NotImplementedError) as error:
        raise InvalidDocument("L’archive DTBook est illisible ou chiffrée.") from error
